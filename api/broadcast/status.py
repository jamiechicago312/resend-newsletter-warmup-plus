import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from email_tools.warmup.broadcast_handlers import broadcast_status_app as app  # noqa: F401
