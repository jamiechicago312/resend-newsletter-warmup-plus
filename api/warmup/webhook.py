import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from email_tools.warmup.handlers import webhook_app as app  # noqa: F401
