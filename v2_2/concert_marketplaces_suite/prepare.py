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
    != "d5ec825d52da2b2c262b0b81747fd8a57ec2422363334891aaa2c495e7ce54e0"
):
    raise SystemExit("Wrong input archive, see README")
dest.mkdir()
with tarfile.open(archive) as source:
    selected = [
        m
        for m in source
        if m.name.split("/")[0] in {"websites", "inputs", "backend-requirements.txt"}
        and m.isfile()
    ]
    source.extractall(dest / "sites", members=selected, filter="data")
for filename in ("Dockerfile", ".dockerignore", "requirements.txt"):
    if (HERE / filename).is_file():
        shutil.copyfile(HERE / filename, dest / filename)
