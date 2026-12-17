# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Runtime configuration."""

import os
import re
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from awful import __version__

SQUIGGLE_BASE_URL = "https://api.squiggle.com.au/"

# The user's email address, sent to Squiggle in the User-Agent (SPEC R12). Read from the
# environment, else from a file of that name in the current folder.
USER_ENV_VAR = "AWFUL_USER"
USER_FILES = (".awful_user", ".awful-user")
_EMAIL = re.compile(r"[^@\s<>(),;:]+@[^@\s<>(),;:]+\.[A-Za-z]{2,}")

MELBOURNE = ZoneInfo("Australia/Melbourne")

# Number of completed seasons to keep locally (SPEC R1).
HISTORY_SEASONS = 10

# Plain `awful` only checks Squiggle for new data if the last sync is older than this.
# `awful update` always checks.
AUTO_SYNC_INTERVAL = timedelta(hours=1)


def is_email(text: str) -> bool:
    """Whether `text` looks like a single email address (you@example.com)."""
    return _EMAIL.fullmatch(text) is not None


def user_file_folder() -> Path:
    """Where awful looks for a .awful_user file: the current folder."""
    return Path.cwd()


def _read_user_file(path: Path) -> str:
    """A .awful_user file's address: its first line, allowing "AWFUL_USER=..." and quotes."""
    try:
        line = path.read_text(encoding="utf-8").strip().splitlines()[0]
    except OSError, UnicodeDecodeError, IndexError:
        return ""
    if "=" in line and line.split("=", 1)[0].strip() == USER_ENV_VAR:
        line = line.split("=", 1)[1]
    return line.strip().strip("\"'").strip()


def awful_user() -> str | None:
    """The user's email address (SPEC R12): AWFUL_USER if it's set to one, else the
    address in a .awful_user (or .awful-user) file in the current folder, else None."""
    value = os.environ.get(USER_ENV_VAR, "").strip()
    if is_email(value):
        return value
    for name in USER_FILES:
        value = _read_user_file(user_file_folder() / name)
        if is_email(value):
            return value
    return None


def user_agent(user: str | None = None) -> str:
    """User-Agent sent to Squiggle (SPEC R12): `awful/<version> (<email>)`, with the
    address from awful_user() unless `user` is given; just `awful/<version>` if none."""
    agent = f"awful/{__version__}"
    user = user or awful_user()
    return f"{agent} ({user})" if user else agent


def default_db_path() -> Path:
    """Per-user data location (SPEC R13), honouring XDG_DATA_HOME."""
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / "awful" / "awful.db"
