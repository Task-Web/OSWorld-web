"""Install the licensed catalogue photos from a configured mirror/bundle matching pinned digests."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
PHOTOS = ROOT / "static" / "products"


def photo_sources(base_url=None):
    base = (base_url or os.environ.get("STORMBARN_MEDIA_BASE_URL", "")).rstrip("/")
    if not base:
        raise RuntimeError(
            "STORMBARN_MEDIA_BASE_URL is not set. Mount pre-verified photos via "
            "STORMBARN_MEDIA_DIR at runtime, or set STORMBARN_MEDIA_BASE_URL to "
            "install pinned media from an offline mirror."
        )
    products = json.loads((ROOT / "data" / "products.json").read_text())
    provenance = json.loads((ROOT / "data" / "provenance.json").read_text())
    for product in products:
        image = product.get("image", "")
        if image.startswith("/media/"):
            source = product["source_provenance"]
            rel = source["image_path"].lstrip("/")
            yield Path(image).name, f"{base}/{rel}", source["image_sha256"]
    for source in provenance["selected_original_images"]:
        rel = source["path"].lstrip("/")
        yield source["filename"], f"{base}/{rel}", source["sha256"]


def install(photo):
    filename, url, digest = photo
    path = PHOTOS / filename
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return
    for attempt in range(4):
        try:
            with urlopen(url, timeout=30) as response:
                image = response.read(2 * 1024 * 1024 + 1)
            break
        except HTTPError as exc:
            if attempt == 3 or (exc.code not in {408, 429} and not 500 <= exc.code < 600):
                raise
        except (URLError, TimeoutError, ConnectionError, HTTPException):
            if attempt == 3:
                raise
        time.sleep(2**attempt)
    if hashlib.sha256(image).hexdigest() != digest:
        raise ValueError("Catalogue image did not match its pinned digest: " + filename)
    pending = path.with_suffix(".tmp")
    pending.write_bytes(image)
    pending.replace(path)


def main():
    PHOTOS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=12) as pool:
        for _ in pool.map(install, photo_sources()):
            pass


if __name__ == "__main__":
    main()
