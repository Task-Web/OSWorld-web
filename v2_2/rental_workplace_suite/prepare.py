"""Materialize a clean Docker context outside the checkout, before publishing."""

import hashlib
from pathlib import Path
import shutil
import sys
import tarfile

HERE = Path(__file__).resolve().parent
archive = Path(sys.argv[1])
dest = Path(sys.argv[2])
if (
    hashlib.sha256(archive.read_bytes()).hexdigest()
    != "cfe33dedefab7238389e5d7d8747d04be411b876021be8f725aea598e2055a4e"
):
    raise SystemExit("Wrong input archive, see README")
dest.mkdir()
shutil.copytree(HERE.parent / "rental_suite", dest, dirs_exist_ok=True)
shutil.copytree(HERE / "server", dest / "server")
with tarfile.open(archive) as source:
    selected = [m for m in source if m.name.split("/")[0] in {"web"} and m.isfile()]
    source.extractall(dest, members=selected, filter="data")
for filename in ("Dockerfile", ".dockerignore", "requirements.txt"):
    if (HERE / filename).is_file():
        shutil.copyfile(HERE / filename, dest / filename)
