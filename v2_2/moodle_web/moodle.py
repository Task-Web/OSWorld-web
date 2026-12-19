"""Install verified official Moodle source and this task's minimal patches.
Database restore and authored input projections belong to the task setup.
"""

import hashlib
from pathlib import Path
import shutil
import tarfile
from urllib.parse import urlsplit

MOODLE_VERSION = "4.5.15"
MOODLE_ARCHIVE_SHA256 = (
    "4587c5d31027a919883a11cc2ece83f2c1ef837a60cfbb2548934cda01a0cb8e"
)


def install_source(archive, target):
    archive = Path(archive).resolve(strict=True)
    target = Path(target).resolve()
    if target.exists():
        raise FileExistsError("Preserve existing Moodle source")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != MOODLE_ARCHIVE_SHA256:
        raise ValueError("Official Moodle archive SHA-256 differs")
    staging = target.with_name(target.name + ".extract")
    if staging.exists():
        raise FileExistsError("Preserve partial source extraction")
    staging.mkdir(parents=True)
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            path = Path(member.name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or member.issym()
                or member.islnk()
                or member.isdev()
            ):
                raise ValueError("Unsafe official source archive member")
        bundle.extractall(staging, filter="data")
    candidates = [
        p for p in staging.iterdir() if p.is_dir() and (p / "version.php").is_file()
    ]
    if len(candidates) != 1:
        raise ValueError("Official archive has an unexpected root")
    candidates[0].rename(target)
    staging.rmdir()
    patches = Path(__file__).resolve().parent / "moodle"
    (target / "lib/browserguard").mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        patches / "request_gate.php", target / "lib/browserguard/request_gate.php"
    )
    for plugin in ("courseaudit", "teachingaudit"):
        shutil.copytree(patches / "local" / plugin, target / "local" / plugin)
    shutil.copytree(patches / "theme/teachingboost", target / "theme/teachingboost")
    return target


def configure(
    program,
    *,
    data_root,
    wwwroot,
    db_host,
    db_port,
    db_name,
    db_user,
    password_file,
    smtp_port=18613
):
    if type(smtp_port) is not int or not 1 <= smtp_port <= 65535:
        raise ValueError("Private SMTP capture requires a valid loopback port")
    program = Path(program).resolve(strict=True)
    data_root = Path(data_root).resolve()
    if (program / "config.php").exists():
        raise FileExistsError("Preserve Moodle configuration")
    origin = urlsplit(wwwroot)
    if (
        origin.scheme not in {"http", "https"}
        or not origin.hostname
        or origin.username
        or origin.password
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
    ):
        raise ValueError("Moodle wwwroot must be an explicit public origin")
    if not str(password_file).startswith("/") or not Path(password_file).is_file():
        raise ValueError("Database password file must be an explicit local file")
    data_root.mkdir(parents=True, exist_ok=True)

    def quote(value):
        return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"

    text = "<?php\nunset($CFG); global $CFG; $CFG = new stdClass();\n"
    text += "$CFG->dbtype='pgsql'; $CFG->dblibrary='native'; $CFG->prefix='mdl_';\n"
    values = {
        "wwwroot": wwwroot.rstrip("/"),
        "dataroot": str(data_root),
        "dbhost": db_host,
        "dbname": db_name,
        "dbuser": db_user,
    }
    for name, value in values.items():
        text += "$CFG->" + name + "=" + quote(value) + ";\n"
    text += "$CFG->dbpass=trim(file_get_contents(" + quote(password_file) + "));\n"
    text += "$CFG->dboptions=['dbport'=>" + str(int(db_port)) + ",'dbsocket'=>''];\n"
    text += """$CFG->admin='admin'; $CFG->directorypermissions=02777; $CFG->noemailever=false; $CFG->noreplyaddress='noreply@westbridge.example';
$CFG->reverseproxy=true;
"""
    text += "$CFG->smtphosts='127.0.0.1:" + str(smtp_port) + "';\n"
    text += "$CFG->smtpsecure=''; $CFG->smtpuser=''; $CFG->smtppass='';\n"
    if origin.scheme == "https":
        text += "$CFG->sslproxy=true;\n"
    text += """
require_once(__DIR__.'/lib/browserguard/request_gate.php');
westbridge_browserguard_enforce($CFG->wwwroot);
require_once(__DIR__.'/lib/setup.php');
"""
    (program / "config.php").write_text(text)
    return program / "config.php"
