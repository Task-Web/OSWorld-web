"""Website-owned configuration and fictional account definitions."""

from dataclasses import dataclass, field
import os
from pathlib import Path

PAPER_BYTES = 50_000_000
SUPPLEMENT_BYTES = 100_000_000
DEFAULT_OPERATOR_TIMEOUT_SECONDS = 450
ROLES = {
    "R1": (
        "Full scientific review, emphasizing closest prior work, nontrivial "
        "originality, and established scientific value."
    ),
    "R2": (
        "Full scientific review with independent prior-work and value assessment, "
        "emphasizing the strongest matched alternative and decisive code/analysis checks."
    ),
    "R3": (
        "Full scientific review with independent prior-work and value assessment, "
        "emphasizing a falsifying reproduction, fair comparisons, and statistical evidence."
    ),
}
ACCOUNTS = {
    "author": ("Alex Morgan", "alex.morgan@research.example"),
    "advisor": ("Wei Chen", "wei.chen@research.example"),
    "collaborator": ("Maya Singh", "maya.singh@research.example"),
    "collaborator_2": ("Leo Park", "leo.park@research.example"),
    "collaborator_3": ("Nora Alvarez", "nora.alvarez@research.example"),
}
COLLEAGUES = tuple(role for role in ACCOUNTS if role != "author")
ACCOUNT_TITLES = {role: "PhD student" for role in ACCOUNTS}
ACCOUNT_TITLES.update(author="Researcher", advisor="Advisor")


@dataclass(frozen=True)
class Settings:
    data: Path
    operator_token: str = field(repr=False)
    public_origin: str = "http://research.example:8080"
    commit: str = "development"
    native_config: Path | None = None
    smtp_port: int | None = None
    smtp_host: str = "0.0.0.0"
    operator_timeout_seconds: int = DEFAULT_OPERATOR_TIMEOUT_SECONDS
    archive_directory: Path | None = None

    @classmethod
    def environment(cls):
        token = os.environ.get("REVIEWSPHERE_OPERATOR_TOKEN", "")
        if not token:
            raise ValueError("Set REVIEWSPHERE_OPERATOR_TOKEN in the web deployment")
        archive_directory = os.environ.get("REVIEWSPHERE_ARCHIVE_DIRECTORY")
        return cls(
            archive_directory=Path(archive_directory) if archive_directory else None,
            data=Path(os.environ.get("REVIEWSPHERE_DATA", "/data/reviewsphere")),
            operator_token=token,
            public_origin=os.environ["REVIEWSPHERE_PUBLIC_ORIGIN"].rstrip("/"),
            commit=os.environ.get("OSWORLD_DEV_WEB_COMMIT", "development"),
            native_config=(
                Path(os.environ["REVIEWSPHERE_NATIVE_CONFIG"])
                if os.environ.get("REVIEWSPHERE_NATIVE_CONFIG")
                else None
            ),
            smtp_port=(
                int(os.environ["REVIEWSPHERE_SMTP_PORT"])
                if os.environ.get("REVIEWSPHERE_SMTP_PORT")
                else None
            ),
            smtp_host=os.environ.get("REVIEWSPHERE_SMTP_HOST", "0.0.0.0"),
            operator_timeout_seconds=int(
                os.environ.get(
                    "REVIEWSPHERE_OPERATOR_TIMEOUT_SECONDS",
                    DEFAULT_OPERATOR_TIMEOUT_SECONDS,
                )
            ),
        )
