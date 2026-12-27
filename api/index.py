import sys
from pathlib import Path

# Vercel runs this file from api/, so add the project root to sys.path.
# This lets us import app and config the same way as run.py.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402

app = create_app()
