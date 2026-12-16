"""Create local-only credentials once. Never put this file's output in a release."""
import os
from pathlib import Path
import secrets

path = Path(__file__).resolve().parents[1] / ".env"
with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
    file.write(f"RB_DB_PASSWORD={secrets.token_hex(32)}\n")
