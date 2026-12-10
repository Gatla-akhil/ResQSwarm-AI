import os
import sys
from pathlib import Path

# Ensure Vercel serverless environment defaults and backend package path
os.environ.setdefault("VERCEL", "1")
BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app, ensure_db_initialized  # noqa: E402

ensure_db_initialized()
