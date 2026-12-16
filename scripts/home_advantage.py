# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Measure each club's record when it hosts a game at its own home ground.

Counts completed home-and-away games (finals left out) in which the listed home team
plays at one of its home grounds (awful.venues.HOME_GROUNDS). Games where the ground is
home to both clubs (e.g. Collingwood v Richmond at the M.C.G.) are counted separately
as "shared", since neither side has the edge. For comparison it also gives each club's
record in games away from its home grounds, so the difference is the home-ground lift.

Writes data/home_advantage.csv for tuning the Home Ground engine (SPEC F4).

Run with: uv run python scripts/home_advantage.py [DB] [CSV]
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from awful.venues import canonical, is_home_ground

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Record:
    wins: int = 0
    losses: int = 0
    draws: int = 0
    margins: list[int] = field(default_factory=list)

    def add(self, margin: int) -> None:
        self.margins.append(margin)
        if margin > 0:
            self.wins += 1
        elif margin < 0:
            self.losses += 1
        else:
            self.draws += 1

    @property
    def games(self) -> int:
        return len(self.margins)

    @property
    def win_pct(self) -> float:
        # Draws count as half a win.
        return 100 * (self.wins + self.draws / 2) / self.games if self.games else 0.0

    @property
    def ratio(self) -> float:
        return self.wins / self.losses if self.losses else float("inf")

    @property
    def avg_margin(self) -> float:
        return sum(self.margins) / self.games if self.games else 0.0


def main() -> None:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "awful.db"
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "home_advantage.csv"

    conn = sqlite3.connect(db_path)
    names = dict(conn.execute("SELECT id, name FROM teams"))
    abbrevs = dict(conn.execute("SELECT id, abbrev FROM teams"))
    rows = conn.execute(
        "SELECT year, venue, hteam_id, ateam_id, hscore, ascore FROM games "
        "WHERE complete = 100 AND is_final = 0 AND hteam_id IS NOT NULL"
    ).fetchall()
    years = sorted({r[0] for r in rows})

    home = defaultdict(Record)  # hosting at own ground, opponent not at home
    shared = defaultdict(Record)  # hosting at a ground that's home to both
    other = defaultdict(Record)  # every other game the club played
    for _year, venue, h, a, hs, as_ in rows:
        venue = canonical(venue)
        h_home = is_home_ground(names[h], venue)
        a_home = is_home_ground(names[a], venue)
        if h_home and a_home:
            shared[h].add(hs - as_)
        elif h_home:
            home[h].add(hs - as_)
        # "Elsewhere" is every game a club played away from its own home grounds.
        if not h_home:
            other[h].add(hs - as_)
        if not a_home:
            other[a].add(as_ - hs)

    teams = sorted(set(home) | set(shared), key=lambda t: names[t])
    header = [
        "team", "abbrev", "games", "wins", "losses", "draws", "win_loss_ratio",
        "win_pct", "avg_margin", "shared_games", "shared_win_pct",
        "elsewhere_games", "elsewhere_win_pct", "elsewhere_avg_margin",
        "win_pct_lift", "margin_lift",
    ]  # fmt: skip
    out = []
    total = Record()
    for t in teams:
        r, s, o = home[t], shared[t], other[t]
        total.margins += r.margins
        total.wins += r.wins
        total.losses += r.losses
        total.draws += r.draws
        out.append([
            names[t], abbrevs[t], r.games, r.wins, r.losses, r.draws,
            round(r.ratio, 2), round(r.win_pct, 1), round(r.avg_margin, 1),
            s.games, round(s.win_pct, 1),
            o.games, round(o.win_pct, 1), round(o.avg_margin, 1),
            round(r.win_pct - o.win_pct, 1), round(r.avg_margin - o.avg_margin, 1),
        ])  # fmt: skip

    with out_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow([f"# seasons {years[0]}-{years[-1]}, completed home-and-away games"])
        w.writerow(header)
        w.writerows(out)

    print(f"Seasons {years[0]}–{years[-1]}, home-and-away games\n")
    print(f"{'Team':<24}{'P':>4}{'W':>4}{'L':>4}{'D':>3}{'W/L':>6}{'Win%':>7}"
          f"{'Marg':>7}{'Else%':>7}{'Lift':>7}{'MLift':>7}")  # fmt: skip
    for row in sorted(out, key=lambda r: -r[14]):
        print(f"{row[0]:<24}{row[2]:>4}{row[3]:>4}{row[4]:>4}{row[5]:>3}{row[6]:>6}"
              f"{row[7]:>7}{row[8]:>7}{row[12]:>7}{row[14]:>7}{row[15]:>7}")  # fmt: skip
    print(
        f"\nAll: {total.games} games, {total.wins}-{total.losses}-{total.draws}, "
        f"W/L {total.ratio:.2f}, win {total.win_pct:.1f}%, "
        f"avg margin {total.avg_margin:+.1f}"
    )
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
