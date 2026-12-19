"""Install, configure, and serve the verified native Moodle application."""

import argparse
import os
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "moodle_web"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    install = commands.add_parser("moodle-source")
    install.add_argument("--archive", type=Path, required=True)
    install.add_argument("--target", type=Path, required=True)
    config = commands.add_parser("moodle-config")
    config.add_argument("--program", type=Path, required=True)
    config.add_argument("--data-root", type=Path, required=True)
    config.add_argument("--wwwroot", required=True)
    config.add_argument("--db-host", required=True)
    config.add_argument("--db-port", type=int, required=True)
    config.add_argument("--db-name", required=True)
    config.add_argument("--db-user", required=True)
    config.add_argument("--password-file", type=Path, required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", "18428")))
    args = parser.parse_args()
    if args.command == "moodle-source":
        from .moodle import install_source

        print(install_source(args.archive, args.target))
    elif args.command == "moodle-config":
        from .moodle import configure

        print(
            configure(
                args.program,
                data_root=args.data_root,
                wwwroot=args.wwwroot,
                db_host=args.db_host,
                db_port=args.db_port,
                db_name=args.db_name,
                db_user=args.db_user,
                password_file=args.password_file,
            )
        )
    else:
        from .server import run_server

        run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
