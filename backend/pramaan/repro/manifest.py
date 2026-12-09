"""Reproducibility utilities: deterministic seeding and run manifests."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import random
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

import numpy as np
from pydantic import BaseModel, ConfigDict


def set_global_seed(seed: int) -> None:
    """Fix Python, NumPy, and hash seeds for reproducible execution."""
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)


def get_code_version(repo_root: Path) -> str:
    """Return current git HEAD short SHA, or a fallback digest of backend source files."""
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo_root,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        ).strip()
        if out:
            return out
    except (subprocess.SubprocessError, OSError):
        pass

    hasher = hashlib.sha256()
    backend_dir = repo_root / "backend"
    if backend_dir.exists():
        for py_file in sorted(backend_dir.rglob("*.py")):
            hasher.update(py_file.relative_to(repo_root).as_posix().encode("utf-8"))
            hasher.update(py_file.read_bytes())
    return f"src-{hasher.hexdigest()[:12]}"


class RunManifest(BaseModel):
    """Immutable audit manifest attached to every forecast, eval, or shock run."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    created_at_utc: str
    dataset_version: str
    dataset_sha256: str
    cutoff_iso: str
    as_of_iso: str
    code_version: str
    python_version: str
    random_seed: int
    model_versions: dict[str, str]
    prompt_hashes: dict[str, str]

    @classmethod
    def build(
        cls,
        *,
        run_id: str,
        dataset_version: str,
        dataset_sha256: str,
        cutoff_iso: str,
        as_of_iso: str,
        repo_root: Path,
        random_seed: int,
        model_versions: Mapping[str, str],
        prompt_hashes: Mapping[str, str],
    ) -> RunManifest:
        return cls(
            run_id=run_id,
            created_at_utc=datetime.now(timezone.utc).isoformat(),
            dataset_version=dataset_version,
            dataset_sha256=dataset_sha256,
            cutoff_iso=cutoff_iso,
            as_of_iso=as_of_iso,
            code_version=get_code_version(repo_root),
            python_version=platform.python_version(),
            random_seed=random_seed,
            model_versions=dict(model_versions),
            prompt_hashes=dict(prompt_hashes),
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.model_dump(), indent=2, sort_keys=True), encoding="utf-8")
