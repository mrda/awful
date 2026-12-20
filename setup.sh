#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies
#
# Install awful's bundled database (data/awful.db) so the first run doesn't need to
# download ten seasons from Squiggle. awful brings it up to date on its next sync.
#
#   ./setup.sh           install, unless you already have a database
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

if [[ -e "$dest" && "${1:-}" != "--force" ]]; then
    echo "✓ You already have a database at $shown; leaving it alone."
    echo "  To replace it (and any saved consensus weights), run: ./setup.sh --force"
    exit 0
fi

mkdir -p "$dest_dir"
cp "$src" "$dest"
echo "✓ Installed awful's database at $shown"
echo "  Run awful to see the current round."
