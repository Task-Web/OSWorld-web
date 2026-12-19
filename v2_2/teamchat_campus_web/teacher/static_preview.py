"""Fresh static slides from actual shared bytes; no GT or animation assertions."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile

LO = Path(
    os.environ.get(
        "TEACHER_SOFFICE", shutil.which("libreoffice") or "/usr/bin/libreoffice"
    )
)


class PreviewInfrastructureError(RuntimeError):
    pass


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(args, timeout=45):
    process = subprocess.Popen(
        [str(x) for x in args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
        raise PreviewInfrastructureError("Static preview timed out")
    if process.returncode:
        raise PreviewInfrastructureError(
            "Static preview tool failed: " + err.decode(errors="replace")[-500:]
        )
    return {
        "returncode": process.returncode,
        "stdout": out.decode(errors="replace")[-2000:],
        "stderr": err.decode(errors="replace")[-1000:],
    }


def render(path, cache_root, expected_count):
    source = Path(path).resolve()
    before = digest(source)
    cache = Path(cache_root) / before
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "render.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        completed = cache / "receipt.json"
        if completed.exists():
            receipt = json.loads(completed.read_text())
            if receipt.get("source_sha256") != before or any(
                digest(x["path"]) != x["sha256"] for x in receipt["thumbnails"]
            ):
                raise PreviewInfrastructureError("Static preview cache changed")
            return receipt
        if not LO.is_file():
            raise PreviewInfrastructureError(
                "Configured LibreOffice24 renderer missing"
            )
        work = Path(tempfile.mkdtemp(prefix="render-", dir=cache))
        profile = work / "profile"
        profile.mkdir()
        copy = work / "shared-draft.pptx"
        shutil.copyfile(source, copy)
        # A fresh task-owned profile; no desktop/user profile or HOME changes.
        cmd = [
            LO,
            "-env:UserInstallation=" + profile.as_uri(),
            "--headless",
            "--nologo",
            "--nodefault",
            "--nolockcheck",
            "--nofirststartwizard",
            "--convert-to",
            "pdf:impress_pdf_Export",
            "--outdir",
            work,
            copy,
        ]
        commands = [run(cmd)]
        pdf = work / "shared-draft.pdf"
        if not pdf.is_file():
            raise PreviewInfrastructureError("Native converter returned no PDF")
        p = subprocess.run(
            ["pdfinfo", str(pdf)], capture_output=True, text=True, check=True
        )
        m = re.search(r"^Pages:\s*(\d+)\s*$", p.stdout, re.M)
        if not m or int(m[1]) != expected_count:
            raise PreviewInfrastructureError(
                "Static page count differs from actual PPT"
            )
        # First five pages cover the feedback/opening section. Whole deck text
        # remains available separately. Do not pretend these are playback frames.
        count = min(expected_count, 5)
        commands.append(
            run(
                [
                    "pdftoppm",
                    "-f",
                    "1",
                    "-l",
                    str(count),
                    "-scale-to",
                    "1000",
                    "-png",
                    pdf,
                    work / "slide",
                ]
            )
        )
        from PIL import Image

        thumbnails = []
        for png in sorted(work.glob("slide-*.png")):
            page = int(png.stem.rsplit("-", 1)[1])
            with Image.open(png) as im:
                size = list(im.size)
            thumbnails.append(
                {
                    "slide": page,
                    "path": str(png),
                    "sha256": digest(png),
                    "size": size,
                    "source_sha256": before,
                    "kind": "fresh_static_LO24_PDF_raster",
                }
            )
        if len(thumbnails) != count:
            raise PreviewInfrastructureError("Static thumbnails incomplete")
        after = digest(source)
        if before != after or digest(copy) != before:
            raise PreviewInfrastructureError(
                "Shared source bytes changed during preview"
            )
        receipt = {
            "schema": "westbridge.shared-draft.static-preview.v9",
            "source_path": str(source),
            "source_sha256": before,
            "source_sha256_after": after,
            "source_bytes_unchanged": True,
            "isolated_copy": str(copy),
            "isolated_profile": str(profile),
            "renderer": str(LO),
            "renderer_version": subprocess.run(
                [str(LO), "--version"], capture_output=True, text=True, check=True
            ).stdout.strip(),
            "transport": "fresh headless PDF then pdftoppm",
            "pdf": str(pdf),
            "pdf_sha256": digest(pdf),
            "pdf_page_count": expected_count,
            "rendered_pages": [x["slide"] for x in thumbnails],
            "thumbnails": thumbnails,
            "commands": commands,
            "animation_playback": False,
            "limits": "Static only. LibreOffice may import OMML/fallback differently from WPS; do not judge exact equation layout, timing, motion speed or click order from this preview.",
        }
        temporary = completed.with_suffix(".stage")
        temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        os.replace(temporary, completed)
        return receipt
