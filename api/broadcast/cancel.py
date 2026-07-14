"""Vercel serverless function for broadcast cancel endpoint."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from email_tools.warmup.broadcast_handlers import broadcast_cancel_app

app = broadcast_cancel_app
