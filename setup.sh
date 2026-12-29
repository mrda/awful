#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies
#
# Install awful's bundled database (data/awful.db) so the first run doesn't need to
# download ten seasons from Squiggle. awful brings it up to date on its next sync.
#
#   ./setup.sh           install, unless you already have a database with something in it
#   ./setup.sh --force   replace your existing database (and any saved consensus weights)

set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/data/awful.db"
dest_dir="${XDG_DATA_HOME:-$HOME/.local/share}/awful"
dest="$dest_dir/awful.db"
tilde="~"  # in a variable: a literal ~ or \~ here prints differently across bash versions
shown="${dest/#$HOME/$tilde}"

if [[ ! -f "$src" ]]; then
    echo "✗ Bundled database not found at $src" >&2
    exit 1
fi

# Whether the database at $dest has no games and no saved consensus weights: awful creates
# one like that when a command runs before there's any data. If in doubt, say no.
is_blank() {
    local python="${src%/data/awful.db}/.venv/bin/python"
    [[ -x "$python" ]] || python=python3
    "$python" - "$dest" 2>/dev/null <<'PY'
import sqlite3
import sys
from pathlib import Path

conn = sqlite3.connect(Path(sys.argv[1]).resolve().as_uri() + "?mode=ro", uri=True)
tables = ("games", "engine_weights", "weight_history")
used = any(conn.execute(f"SELECT EXISTS (SELECT 1 FROM {t})").fetchone()[0] for t in tables)
sys.exit(1 if used else 0)
PY
}

if [[ -e "$dest" && "${1:-}" != "--force" ]] && ! is_blank; then
    echo "✓ You already have a database at $shown; leaving it alone."
    echo "  To replace it (and any saved consensus weights), run: ./setup.sh --force"
    exit 0
fi

mkdir -p "$dest_dir"
# An interrupted write leaves a journal, which SQLite would apply to the new file.
rm -f "$dest-journal" "$dest-wal" "$dest-shm"
cp "$src" "$dest"
echo "✓ Installed awful's database at $shown"
echo "  Run awful to see the current round."
