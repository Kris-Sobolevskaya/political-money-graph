"""Local configuration: secrets come from the environment or a git-ignored .env file."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fec_api_key():
    """The OpenFEC API key from FEC_API_KEY or the repo's .env file (never committed)."""
    key = os.environ.get("FEC_API_KEY")
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "FEC_API_KEY":
                key = value.strip()
    if not key:
        raise RuntimeError("FEC_API_KEY is not set; see docs/RUNBOOK.md")
    return key


def sec_user_agent():
    """User-Agent for SEC EDGAR requests; the SEC blocks requests without contact details."""
    value = os.environ.get("SEC_USER_AGENT")
    env_file = ROOT / ".env"
    if not value and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, rest = line.partition("=")
            if name.strip() == "SEC_USER_AGENT":
                value = rest.strip()
    if not value:
        raise RuntimeError("SEC_USER_AGENT is not set, e.g. 'Project Name contact@example.org'")
    return value
