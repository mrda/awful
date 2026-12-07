# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Capture live Squiggle responses into tests/fixtures/squiggle/ (SPEC R15).

Makes live network requests; only run deliberately:

    uv run python scripts/capture_fixtures.py 2026 2027

Also saves official standings for the first year: final, and after STANDINGS_ROUND.
"""

import json
import sys
from pathlib import Path

from awful.squiggle import SquiggleClient

STANDINGS_ROUND = 10

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "squiggle"


def save(name: str, data: dict) -> None:
    path = FIXTURES / f"{name}.json"
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(f"wrote {path.relative_to(Path.cwd())}")


def main(years: list[int]) -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    with SquiggleClient() as client:
        save("teams", client.fetch("teams"))
        for year in years:
            save(f"games_{year}", client.fetch("games", year=year))
        if years:
            year = years[0]
            save(f"standings_{year}", client.fetch("standings", year=year))
            save(
                f"standings_{year}_r{STANDINGS_ROUND}",
                client.fetch("standings", year=year, round=STANDINGS_ROUND),
            )


if __name__ == "__main__":
    main([int(y) for y in sys.argv[1:]])
