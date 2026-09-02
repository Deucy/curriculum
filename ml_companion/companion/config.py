"""Where things live and the handful of numbers worth tuning.

Everything is under one directory so that backing the whole companion up
means copying one folder, and deleting his data means deleting one folder.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Learning Companion"

# Overridable so a test run never touches the real child's history.
DATA_DIR = Path(os.environ.get("COMPANION_DATA_DIR", Path.home() / ".learning_companion"))
DB_PATH = DATA_DIR / "companion.db"
CUSTOM_CONTENT_PATH = DATA_DIR / "custom_content.json"

# Bound to the loopback address deliberately: the server is reachable from
# this computer and from nowhere else on the network.
HOST = os.environ.get("COMPANION_HOST", "127.0.0.1")
PORT = int(os.environ.get("COMPANION_PORT", "8777"))

# --- Session shape ---------------------------------------------------
# Short by design. A six-year-old's productive attention is roughly ten
# minutes, and a session that ends while he still wants more is the one he
# comes back to tomorrow.
SESSION_LENGTH = 12
MIN_SESSION_LENGTH = 6

# --- Selection policy -------------------------------------------------
# The difficulty we aim for. Adult adaptive systems target around 0.7-0.8;
# this is pitched higher because for a young child, momentum and confidence
# are worth more than information gain per question.
TARGET_SUCCESS_RATE = 0.82
# Never let a session get harder than this.
MIN_SUCCESS_RATE = 0.55

# Roughly how much of a session goes to review of things already due,
# versus new material. The rest is padding from whatever is closest to the
# target difficulty.
REVIEW_FRACTION = 0.5
NEW_MATERIAL_FRACTION = 0.25

# The recall probability at which an item is worth showing again.
REVIEW_TARGET_RECALL = 0.88

# Re-fit the per-skill knowledge parameters after this many new answers.
REFIT_EVERY_N_ATTEMPTS = 60


def ensure_data_dir() -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR
