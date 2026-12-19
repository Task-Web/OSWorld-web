"""Stage the pinned site snapshot and matching TeamChat sources outside the checkout."""

import hashlib
from pathlib import Path
import shutil
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SNAPSHOT_SHA256 = "a29d044dc46ae0bc43a8246c50ac545def8dc52429e466d29393da30ad8d0ca3"


def prepare(archive: Path, dest: Path) -> None:
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SNAPSHOT_SHA256:
        raise SystemExit("Wrong input archive, see README")
    dest.mkdir()
    sites = dest / "sites"
    with tarfile.open(archive) as source:
        selected = [
            m
            for m in source
            if m.isfile() and m.name.startswith(("researchdesk/", "teamchat/backend/"))
        ]
        source.extractall(sites, members=selected, filter="data")
    # Replace the snapshot's remote placeholders with the released inline images.
    service = sites / "teamchat/backend/app/teamchat_service.py"
    text = service.read_text()
    start = text.index("AVATAR_URLS = [")
    end = text.index("\n]", text.index("ATTACHMENT_IMAGE_URLS = [", start)) + 2
    offline = (HERE / "offline_images.py").read_text().rstrip()
    service.write_text(text[:start] + offline + text[end:])

    shutil.copytree(
        HERE / "frontend", dest / "frontend",
        ignore=shutil.ignore_patterns("node_modules", "dist", ".git", ".env*", ".vite"),
    )
    for name in ("Dockerfile", ".dockerignore", "requirements.txt"):
        shutil.copyfile(HERE / name, dest / name)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
