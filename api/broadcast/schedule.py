import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from email_tools.warmup.broadcast_handlers import schedule_broadcast_app as app  # noqa: F401
