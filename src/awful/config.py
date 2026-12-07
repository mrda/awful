"""Runtime configuration."""

import os

from awful import __version__

SQUIGGLE_BASE_URL = "https://api.squiggle.com.au/"

CONTACT_ENV_VAR = "AWFUL_CONTACT"


def user_agent() -> str:
    """User-Agent sent to Squiggle (SPEC R12).

    Contact details are only included if the user sets AWFUL_CONTACT themselves.
    """
    agent = f"awful/{__version__}"
    contact = os.environ.get(CONTACT_ENV_VAR, "").strip()
    return f"{agent} ({contact})" if contact else agent
