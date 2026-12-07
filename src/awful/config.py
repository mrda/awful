# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Runtime configuration."""

import os
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from awful import __version__

SQUIGGLE_BASE_URL = "https://api.squiggle.com.au/"

CONTACT_ENV_VAR = "AWFUL_CONTACT"

MELBOURNE = ZoneInfo("Australia/Melbourne")

# Number of completed seasons to keep locally (SPEC R1).
HISTORY_SEASONS = 10

# Plain `awful` only checks Squiggle for new data if the last sync is older than this.
# `awful update` always checks.
AUTO_SYNC_INTERVAL = timedelta(hours=1)


def user_agent() -> str:
    """User-Agent sent to Squiggle (SPEC R12).

    Contact details are only included if the user sets AWFUL_CONTACT themselves.
    """
    agent = f"awful/{__version__}"
    contact = os.environ.get(CONTACT_ENV_VAR, "").strip()
    return f"{agent} ({contact})" if contact else agent


def default_db_path() -> Path:
    """Per-user data location (SPEC R13), honouring XDG_DATA_HOME."""
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / "awful" / "awful.db"
