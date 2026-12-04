"""Shared Investor Agent test setup.

Settings require DATABASE_URL at import time. Unit and API tests never connect,
so a placeholder is enough; integration tests skip when the database is down.
"""

from pathlib import Path

from dotenv import load_dotenv

# Load from project root .env if available
_env_file = Path(__file__).resolve().parents[2] / ".env"
if _env_file.exists():
    load_dotenv(_env_file)
