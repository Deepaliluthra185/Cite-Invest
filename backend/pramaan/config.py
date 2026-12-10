"""Runtime configuration for Pramaan."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

IST = ZoneInfo("Asia/Kolkata")
_HERE = Path(__file__).resolve()
ROOT_DIR = _HERE.parents[1] if (_HERE.parents[1] / "data").exists() else _HERE.parents[2]


def parse_ist_datetime(value: str | datetime) -> datetime:
    """Parse an ISO datetime string or normalize a datetime into timezone-aware IST."""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from environment variables."""

    data_dir: Path
    cutoff_at: datetime
    llm_provider: str
    llm_model: str
    llm_cache_dir: Path
    random_seed: int
    gemini_api_key: str | None
    gnani_api_key: str | None

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Settings:
        """Load settings from optional .env file and process environment."""
        if env_file is not None and env_file.exists():
            load_dotenv(env_file)
        else:
            default_env = ROOT_DIR / ".env"
            if default_env.exists():
                load_dotenv(default_env)

        data_dir = Path(os.getenv("PRAMAAN_DATA_DIR", str(ROOT_DIR / "data" / "competition_dataset")))
        if not data_dir.is_absolute():
            data_dir = ROOT_DIR / data_dir

        default_cache = (
            Path(os.environ["DATA_DIR"]) / "llm_cache"
            if os.getenv("DATA_DIR")
            else ROOT_DIR / ".cache" / "llm"
        )
        cache_dir = Path(os.getenv("PRAMAAN_LLM_CACHE_DIR", str(default_cache)))
        if not cache_dir.is_absolute():
            cache_dir = ROOT_DIR / cache_dir

        cutoff_raw = os.getenv("PRAMAAN_CUTOFF_ISO", "2026-06-30T23:59:59+05:30")
        return cls(
            data_dir=data_dir,
            cutoff_at=parse_ist_datetime(cutoff_raw),
            llm_provider=os.getenv("PRAMAAN_LLM_PROVIDER", "mock"),
            llm_model=os.getenv("PRAMAAN_LLM_MODEL", "gemini-2.5-flash"),
            llm_cache_dir=cache_dir,
            random_seed=int(os.getenv("PRAMAAN_RANDOM_SEED", "42")),
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            gnani_api_key=os.getenv("GNANI_API_KEY") or None,
        )
