# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""The web page's HTML, with each asset link tagged with a version of its contents.

Browsers and static hosts cache CSS and JavaScript (GitHub Pages for 10 minutes, browsers
often longer). Without a version, a visitor can get new data with old code after an
update. `static/app.js` becomes `static/app.js?v=<hash of the file>`, so a changed file
is always fetched afresh and an unchanged one stays cached.
"""

from __future__ import annotations

import hashlib
import re
from functools import cache
from importlib.resources import files

_ASSET = re.compile(r'((?:href|src)="static/)([\w.-]+)(")')


def _static():
    return files("awful.web").joinpath("static")


@cache
def asset_version(name: str) -> str:
    """A short hash of the static file `name`'s contents."""
    return hashlib.sha256(_static().joinpath(name).read_bytes()).hexdigest()[:12]


def index_html() -> str:
    """index.html with every static/ link versioned (cached per process: files don't change)."""
    html = _static().joinpath("index.html").read_text(encoding="utf-8")
    return _ASSET.sub(lambda m: f"{m[1]}{m[2]}?v={asset_version(m[2])}{m[3]}", html)
