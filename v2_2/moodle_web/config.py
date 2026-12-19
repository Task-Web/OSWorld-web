"""Explicit per-attempt bindings; no historical source or state fallbacks."""

from dataclasses import dataclass
import importlib
import importlib.util
import json
import os
import sys
from pathlib import Path


def required_path(name, *, directory=False):
    raw = os.environ.get(name)
    if not raw or not Path(raw).is_absolute():
        raise ValueError(name + " must be an explicit absolute path")
    value = Path(raw).resolve(strict=True)
    if directory and not value.is_dir():
        raise ValueError(name + " must name a directory")
    if not directory and not value.is_file():
        raise ValueError(name + " must name a file")
    return value


@dataclass(frozen=True)
class Bindings:
    task_root: Path
    material_root: Path
    state_root: Path
    clock_module: str

    @classmethod
    def from_env(cls):
        roots = [
            required_path(name, directory=True)
            for name in (
                "TEACHER_TASK_ROOT",
                "TEACHER_MATERIAL_ROOT",
                "TEACHER_STATE_ROOT",
            )
        ]
        clock = os.environ.get("TEACHER_CLOCK_MODULE")
        if not clock:
            raise ValueError("TEACHER_CLOCK_MODULE is required")
        return cls(*roots, clock)

    def material(self, relative):
        value = (self.material_root / relative).resolve(strict=True)
        if not value.is_relative_to(self.material_root) or not value.is_file():
            raise ValueError("Material leaves its configured root")
        return value

    def clock_class(self):
        target = Path(self.clock_module)
        if target.is_absolute():
            if target.is_dir():
                target = target / "attempt_clock.py"
            target = target.resolve(strict=True)
            if not target.is_file():
                raise ValueError("TEACHER_CLOCK_MODULE must name its source file")
            spec = importlib.util.spec_from_file_location(
                "teacher_companion_clock", target
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
        else:
            if "/" in self.clock_module or self.clock_module.startswith("."):
                raise ValueError(
                    "Clock binding must be an absolute source file or module name"
                )
            module = importlib.import_module(self.clock_module)
        return module.AttemptClock


def read_mail_config():
    config = json.loads(required_path("TEACHER_MAILHUB_CONFIG").read_text())
    needed = {"identity", "teacher", "attempt_id", "attempt_ledger"}
    if not needed <= config.keys():
        raise ValueError("Mail config is missing per-attempt identity or clock binding")
    if not Path(config["attempt_ledger"]).is_absolute():
        raise ValueError("Attempt ledger must have an absolute path")
    return config


def repository_root():
    return Path(__file__).resolve().parent.parent
