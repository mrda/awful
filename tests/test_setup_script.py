# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""setup.sh installs the bundled database without losing anything already there."""

import os
import subprocess
from pathlib import Path

from builders import ANTS, BEES, game, store

from awful import db
from awful.config import default_db_path

ROOT = Path(__file__).parent.parent


def setup(*args: str) -> str:
    done = subprocess.run(
        [ROOT / "setup.sh", *args], env=os.environ, capture_output=True, text=True, check=True
    )
    return done.stdout


def installed() -> bool:
    return default_db_path().read_bytes() == (ROOT / "data" / "awful.db").read_bytes()


def test_installs_when_there_is_no_database():
    assert "Installed" in setup()
    assert installed()


def test_replaces_a_blank_database():
    db.connect(default_db_path()).close()  # as any command run before there's data leaves
    assert "Installed" in setup()
    assert installed()


def test_leaves_games_alone_unless_forced():
    conn = db.connect(default_db_path())
    store(conn, [game(2026, 1, ANTS, BEES, 90, 60)])
    conn.commit()
    conn.close()
    assert "leaving it alone" in setup()
    assert not installed()
    assert "Installed" in setup("--force")
    assert installed()


def test_leaves_saved_weights_alone():
    conn = db.connect(default_db_path())
    db.set_engine_weights(conn, {"Ladder": 100})
    conn.close()
    assert "leaving it alone" in setup()
    assert not installed()


def test_leaves_an_unreadable_file_alone():
    default_db_path().parent.mkdir(parents=True)
    default_db_path().write_text("not a database")
    assert "leaving it alone" in setup()
    assert default_db_path().read_text() == "not a database"


def test_force_drops_an_interrupted_write():
    conn = db.connect(default_db_path())
    store(conn, [game(2026, 1, ANTS, BEES, 90, 60)])
    conn.commit()
    conn.close()
    leftovers = [Path(f"{default_db_path()}{end}") for end in ("-journal", "-wal", "-shm")]
    for path in leftovers:
        path.write_text("half a write")
    setup("--force")
    assert installed()
    assert not any(path.exists() for path in leftovers)
