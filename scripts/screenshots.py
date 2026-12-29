# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Michael Davies

"""Render awful's terminal views, or its static site, to PNG for visual checks
(CLAUDE.md guideline 1).

Uses a copy of the local database with default consensus weights, never touches the
network, and writes PNGs (via headless Chrome) to the given directory:

    uv run python scripts/screenshots.py /tmp/awful-shots
    uv run python scripts/screenshots.py site /tmp/awful-site-shots

`site` builds the static site (SPEC R38) under /awful/, serves it locally the way GitHub
Pages does (404.html for unknown addresses), checks that every round's page and data
load, then screenshots it at desktop and phone widths, in light and dark.
"""

import functools
import http.server
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from rich.console import Console
from rich.text import Text
from typer.testing import CliRunner

import awful.cli
from awful.config import default_db_path

VIEWS = {
    "round-upcoming": ["round", "2027", "1"],
    "round-history": ["round", "2021", "6"],
    "engines": ["engines"],
    "engines-explain": ["engines", "explain"],
    "consensus": ["consensus"],
    "ladder-final": ["ladder", "2021"],
    "ladder-round": ["ladder", "2021", "6"],
    "help": ["--help"],
    "missing-round": ["round", "1990", "1"],
}
WIDTHS = {"narrow": 60, "wide": 120}
CHROME = (
    shutil.which("google-chrome")
    or shutil.which("chromium")
    or next(
        (
            str(p)
            for p in [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
            if p.exists()
        ),
        None,
    )
)

# Static site views: name -> address under the base URL.
SITE_BASE = "/awful/"
SITE_VIEWS = {
    "played": "2021/6/",
    "upcoming": "2027/1/",
    "not-found": "2031/9/",
    "results": "2021/6/#results",  # opens the Results dialog (see OPEN_DIALOG)
    "ladder": "2021/6/#ladder",
    "menu": "2021/6/#menu",  # the masthead menu, open
    "team": "2021/6/#team",  # the first team's pop-up
    "weights": "2021/6/#weights",  # the Consensus dialog
    "unassigned": "2021/6/#unassigned",  # the Consensus dialog with points unassigned
    "randomised": "2021/6/#randomised",  # the Consensus dialog after Randomise!
    "explain": "2021/6/#explain",  # the Consensus dialog, hovering over an engine's name
    "crows": "2021/6/#crows",  # the Konami code's crow, with its streamers
    "flags": "2021/6/#flags",  # the scoreboard's flags, once the crow is closed
    "team-results": "2021/6/#team-results",  # Team Results for a played season
    "team-results-upcoming": "2027/6/#team-results-upcoming",  # a season still to come
    "custom": "2021/6/#custom",  # the round with Home Ground's 10% moved to Ground Advantage
    "custom-results": "2021/6/#custom-results",  # then Tipping Results with those weights
    "custom-ladder": "2027/6/#custom-ladder",  # and a predicted ladder with them
}
# Added to the screenshot copies of two rounds' pages: #results, #ladder, #team, #weights
# or #menu opens that dialog (or the menu) once the round has loaded, so the dialogs can be captured
# too; #unassigned frees some points in the Consensus dialog and #randomised presses
# Randomise! there, #explain hovers over its second engine's name, and #crows types the
# Konami code (shot while its streamers fall), as #flags does before closing the crow, to
# show the scoreboard's flags; #custom moves Home Ground's
# weight to Ground Advantage and closes it, and #custom-results or #custom-ladder then
# opens that dialog.
OPEN_DIALOG = """<script type="module">
const which = location.hash.slice(1);
// After the first-load hold (FIRST_LOAD_MS in app.js), when the buttons are enabled.
const opener = () => which === "team"
  ? document.querySelector(".team-link")
  : which.startsWith("team-results")
    ? document.getElementById("team-results-open")
    : document.getElementById(`${which}-open`);
function move(engine, value) {
  const slider = document.getElementById(`weight-${engine}`);
  slider.value = value;
  slider.dispatchEvent(new Event("input"));
}
// Home Ground down to 0% and Ground Advantage up to 10%: the other engines keep theirs.
function customise() {
  document.getElementById("weights-open").click();
  move("home-ground", 0);
  move("ground-advantage", 10);
  document.getElementById("weights-close").click();
}
if (which === "crows" || which === "flags") {
  setTimeout(() => {
    const keys = ["ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown", "ArrowLeft", "ArrowRight",
      "ArrowLeft", "ArrowRight", "b", "a"];
    for (const key of keys) document.dispatchEvent(new KeyboardEvent("keydown", { key }));
    if (which === "flags") return document.querySelector(".crows-ok").click();
    // Headless Chrome doesn't run the animations here: pause them part-way down instead.
    for (const a of document.getAnimations()) {
      if (!a.animationName?.startsWith("streamer-")) {
        try { a.finish(); } catch { a.pause(); } // the crow, settled (finish throws if endless)
      } else {
        if (a.animationName === "streamer-fall") a.currentTime = 1500 + Math.random() * 4500;
        a.pause();
      }
    }
  }, 1500);
} else if (which === "explain") {
  setTimeout(() => {
    document.getElementById("weights-open").click();
    const title = document.querySelectorAll(".weight-title")[1];
    title.dispatchEvent(new MouseEvent("mouseenter"));
  }, 3000);
} else if (which === "randomised") {
  setTimeout(() => {
    document.getElementById("weights-open").click();
    document.getElementById("weights-random").click();
  }, 3000);
} else if (which === "unassigned") {
  setTimeout(() => {
    document.getElementById("weights-open").click();
    move("home-ground", 0); // 10 points left unassigned
    move("break", 2);
  }, 3000);
} else if (which.startsWith("custom")) {
  setTimeout(customise, 3000);
  const then = which.split("-")[1]; // results or ladder: open it with the new weights
  if (then) setTimeout(() => document.getElementById(`${then}-open`).click(), 3500);
} else if (which) setTimeout(() => opener()?.click(), 3000);
</script>"""
SITE_SIZES = {"desktop": (1280, 1500), "mobile": (390, 1500)}
# Also shot at a laptop's screen size, to check they fit without scrolling.
LAPTOP_VIEWS = {"weights", "unassigned", "randomised", "team-results"}
LAPTOP = (1440, 900)
# Shot with motion on, because what they show is an animation (the rest have it off).
MOTION_VIEWS = {"crows"}


def capture(args: list[str], width: int, db: Path) -> Console:
    console = Console(
        record=True,
        width=width,
        force_terminal=True,
        force_interactive=False,
        highlight=False,
        color_system="truecolor",
    )
    awful.cli.console = console
    awful.cli.err_console = console
    env = {"COLUMNS": str(width), "FORCE_COLOR": "1"}
    result = CliRunner().invoke(awful.cli.app, ["--db", str(db), *args], env=env)
    if not console.export_text(clear=False).strip():
        # typer prints --help through its own console, so replay what it wrote
        console.print(Text.from_ansi(result.output), end="")
    return console


def _chrome() -> str:
    if CHROME is None:
        raise SystemExit("Needs Google Chrome or Chromium for the screenshots.")
    return CHROME


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "awful.db"
        shutil.copy(default_db_path(), db)
        capture(["consensus", "reset"], 80, db)
        for name, args in VIEWS.items():
            for label, width in WIDTHS.items():
                svg = Path(tmp) / f"{name}-{label}.svg"
                capture(args, width, db).save_svg(str(svg), title=f"awful {' '.join(args)}")
                png = out / f"{name}-{label}.png"
                subprocess.run(
                    [
                        _chrome(),
                        "--headless",
                        "--disable-gpu",
                        "--hide-scrollbars",
                        f"--screenshot={png}",
                        f"--window-size={width * 9 + 80},1400",
                        svg.as_uri(),
                    ],
                    check=True,
                    capture_output=True,
                )
                subprocess.run(["magick", png, "-trim", "+repage", png], check=True)
                print(png)


class _PagesHandler(http.server.SimpleHTTPRequestHandler):
    """Like GitHub Pages: folders serve their index.html; anything else gets 404.html."""

    not_found: Path

    def send_error(self, code, message=None, explain=None):
        if code != 404:
            return super().send_error(code, message, explain)
        body = self.not_found.read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def _serve(root: Path, site: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = type("Handler", (_PagesHandler,), {"not_found": site / "404.html"})
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(handler, directory=str(root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}{SITE_BASE}"


def _get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def check_links(base: str) -> int:
    """Every round's page, data and ladder, plus the shared files; returns what was checked."""
    status, body = _get(base + "data/seasons.json")
    assert status == 200, "data/seasons.json didn't load"
    seasons = json.loads(body)
    paths = ["", "static/app.css", "static/app.js", "data/build.json", "data/engines.json"]
    for season in seasons["seasons"]:
        for rnd in season["rounds"]:
            year, number = season["year"], rnd["number"]
            paths += [f"{year}/{number}/", f"data/rounds/{year}/{number}.json"]
            paths += [f"data/ladder/{year}/{number}.json"]
    bad = []
    for path in paths:
        status, body = _get(base + path)
        if status != 200:
            bad.append(f"{status} {path}")
        elif path.endswith(".json"):
            json.loads(body)  # each file must parse
        elif path.endswith("/") or path == "":
            if f'<base href="{SITE_BASE}" />' not in body.decode():
                bad.append(f"no base href: {path}")
    status, body = _get(base + "no/such/page")
    if status != 404 or b'id="not-found"' not in body:
        bad.append(f"{status} for an unknown address, expected the 404 page")
    if bad:
        raise SystemExit("Broken links:\n  " + "\n  ".join(bad))
    return len(paths) + 1


HEADLESS_MIN_WIDTH = 500  # headless Chrome won't lay out a window narrower than this
# Shows ?src= in an iframe ?w= by ?h= CSS pixels, centred, for narrow screenshots
# (sips crops from the centre).
FRAME = """<!doctype html><body style="margin:0"><script>
const q = new URLSearchParams(location.search), f = document.createElement("iframe");
f.src = q.get("src");
f.style.cssText = "border:0;display:block;margin:0 auto";
f.style.width = `${q.get("w")}px`;
f.style.height = `${q.get("h")}px`;
document.body.append(f);
</script>"""


def _chrome_shot(
    url: str, png: Path, width: int, height: int, dark: bool, motion: bool = False
) -> None:
    """Screenshot `url` at `width` CSS pixels, with animations at rest (unless `motion`).

    Below headless Chrome's minimum width the page goes in an iframe of the right width,
    and the shot is cropped to it (with macOS's sips, which crops from the centre).
    """
    narrow = width < HEADLESS_MIN_WIDTH
    if narrow:  # frame.html is served beside the site (see site_main)
        origin = url.split(SITE_BASE, 1)[0]
        query = urllib.parse.urlencode({"src": url, "w": width, "h": height})
        url = f"{origin}/frame.html?{query}"
    subprocess.run(
        [
            _chrome(),
            "--headless",
            "--disable-gpu",
            "--hide-scrollbars",
            "--virtual-time-budget=8000",  # let the page fetch and render its round
            # Stamps and cards shown as they settle.
            *([] if motion else ["--force-prefers-reduced-motion"]),
            *(["--force-dark-mode"] if dark else []),
            f"--screenshot={png}",
            f"--window-size={max(width, HEADLESS_MIN_WIDTH)},{height}",
            url,
        ],
        check=True,
        capture_output=True,
    )
    if narrow:
        subprocess.run(
            ["sips", "-c", str(height), str(width), str(png)],
            check=True,
            capture_output=True,
        )


def site_main(out: Path) -> None:
    import awful.static

    if CHROME is None:
        raise SystemExit("Needs Google Chrome or Chromium for the screenshots.")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "awful.db"
        shutil.copy(default_db_path(), db)
        capture(["consensus", "reset"], 80, db)
        root = Path(tmp) / "pages"
        site = root / SITE_BASE.strip("/")
        result = awful.static.build(db, site, SITE_BASE)
        print(f"built {result.rounds} rounds, {result.bytes / 1_000_000:.1f} MB")
        for page in (site / "2021" / "6" / "index.html", site / "2027" / "6" / "index.html"):
            page.write_text(page.read_text().replace("</body>", OPEN_DIALOG + "</body>"))
        (root / "frame.html").write_text(FRAME)
        server, base = _serve(root, site)
        try:
            print(f"checked {check_links(base)} addresses: all load")
            for name, path in SITE_VIEWS.items():
                sizes = dict(SITE_SIZES) | ({"laptop": LAPTOP} if name in LAPTOP_VIEWS else {})
                for size, (width, height) in sizes.items():
                    for scheme in ("light", "dark"):
                        png = out / f"site-{name}-{size}-{scheme}.png"
                        dark, motion = scheme == "dark", name in MOTION_VIEWS
                        _chrome_shot(base + path, png, width, height, dark, motion)
                        print(png)
        finally:
            server.shutdown()


if __name__ == "__main__":
    if sys.argv[1:2] == ["site"]:
        site_main(Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/awful-site-shots"))
    else:
        main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/awful-shots"))
