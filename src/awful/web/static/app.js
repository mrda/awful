// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Michael Davies

// The round page (SPEC R31–R33, R35). Reads the JSON API and renders it. Text from the
// API is always set with textContent, never parsed as HTML.
//
// The same page serves `awful serve` and the static site (R38). <meta name="awful-data">
// says where the data comes from: "api" (the server) or "static" (saved JSON files), and
// <base href> gives the path the site lives under, e.g. "/" or "/awful/".

const $ = (id) => document.getElementById(id);
const TITLE = document.title;
const STATIC = document.querySelector('meta[name="awful-data"]')?.content === "static";
const BASE = new URL(document.baseURI).pathname.replace(/\/?$/, "/");
const ROUTE = /^(\d{4})\/(\d+)\/?$/;

const state = { seasons: [], year: null, number: null, detail: null, explanations: null, built: null };

// --- small helpers ----------------------------------------------------------

function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "style") {
      for (const [prop, val] of Object.entries(value)) {
        if (prop.startsWith("--")) node.style.setProperty(prop, val);
        else node.style[prop] = val;
      }
    } else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

const pct = (share) => `${Math.round(share * 100)}%`;
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Where an API path's answer lives, relative to the base: the server's endpoint, or the
// file `awful static` saved it to (api/rounds/2026/6 -> data/rounds/2026/6.json).
function dataUrl(path) {
  return STATIC ? `data/${path.replace(/^api\//, "")}.json` : path;
}

let dataStamp = null; // which data the server's answers come from (X-Awful-Data)
let dataChanged = false; // it has been updated since the page loaded its seasons

async function fetchJson(path) {
  let response;
  try {
    response = await fetch(dataUrl(path), { headers: { Accept: "application/json" } });
  } catch {
    throw new Error(
      STATIC
        ? "Couldn't reach awful. Check your connection, then try again."
        : "Couldn't reach awful. Check that awful serve is still running, then try again.",
    );
  }
  const stamp = response.headers.get("X-Awful-Data");
  if (stamp) {
    dataChanged ||= dataStamp !== null && stamp !== dataStamp;
    dataStamp = stamp;
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (STATIC && response.status === 404) throw new Error("That isn't in this copy of awful.");
    throw new Error(body.error || `The server answered ${response.status}.`);
  }
  return body;
}

// The static site stores the engines' explanations once (data/engines.json) rather than
// in every round, so fetch them once and attach them as the server would.
let explanations = null;

async function api(path) {
  const body = await fetchJson(path);
  if (STATIC && path.startsWith("api/rounds/") && !body.explanations) {
    explanations ??= fetchJson("api/engines").catch((error) => {
      explanations = null;
      throw error;
    });
    body.explanations = await explanations;
  }
  return body;
}

// --- routing: the year and round live in the URL (R31) ------------------------

// The page's address; static hosts also serve each folder's index.html by name.
const pagePath = () => location.pathname.replace(/\/index\.html$/, "/");

function routeFromPath() {
  const path = pagePath();
  if (!path.startsWith(BASE)) return null;
  const match = ROUTE.exec(path.slice(BASE.length));
  return match ? { year: Number(match[1]), number: Number(match[2]) } : null;
}

// Static hosts serve each round as a folder (2026/6/index.html), so keep the slash there.
function setUrl(year, number, { replace = false } = {}) {
  const path = `${BASE}${year}/${number}${STATIC ? "/" : ""}`;
  if (location.pathname === path) return;
  history[replace ? "replaceState" : "pushState"]({ year, number }, "", path);
}

// --- page views (R38): only a site built with awful static --goatcounter ---------

// The page moves between rounds without reloading, so each address is counted from here
// rather than by GoatCounter's script as it loads.
const counter = document.querySelector("script[data-goatcounter]");
let countedPath = null;

function countView() {
  const path = pagePath();
  if (!counter || path === countedPath) return;
  const view = { path, title: document.title };
  // Later views came from the round before, not from the site that led here.
  if (countedPath !== null) view.referrer = location.origin + countedPath;
  countedPath = path;
  const send = () => {
    if (document.visibilityState === "hidden") {
      document.addEventListener("visibilitychange", send, { once: true }); // opened in the background
      return;
    }
    try {
      window.goatcounter.count(view);
    } catch {} // counting must never get in the way of the tips
  };
  if (window.goatcounter?.count) send();
  else counter.addEventListener("load", send, { once: true }); // never, if it's blocked
}

function seasonFor(year) {
  return state.seasons.find((s) => s.year === year) || null;
}

function hasRound(route) {
  return Boolean(route && seasonFor(route.year)?.rounds.some((r) => r.number === route.number));
}

// --- the static site's build time (R38) -----------------------------------------

// Melbourne time, as the rest of the page: "Wed 16 Dec, 2:54pm AEDT".
function melbourne(date, parts) {
  const fields = Object.fromEntries(
    new Intl.DateTimeFormat("en-AU", { timeZone: "Australia/Melbourne", hour12: true, ...parts })
      .formatToParts(date)
      .map((part) => [part.type, part.value]),
  );
  const time = `${fields.hour}:${fields.minute}${(fields.dayPeriod || "").toLowerCase().replace(/\W/g, "")}`;
  const zone = fields.timeZoneName ? ` ${fields.timeZoneName}` : "";
  return parts.weekday ? `${fields.weekday} ${fields.day} ${fields.month}, ${time}${zone}` : time;
}

function showBuildNote() {
  if (!state.built) return;
  const when = melbourne(state.built, {
    weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short",
  });
  $("build-note").textContent = `Tips and scores as of ${when}.`;
  $("build-note").hidden = false;
}

// --- controls ----------------------------------------------------------------

function fillControls() {
  const years = $("year");
  years.replaceChildren(
    ...state.seasons.map((s) => h("option", { value: s.year, selected: s.year === state.year }, s.year)),
  );
  years.disabled = state.seasons.length === 0;

  const rounds = seasonFor(state.year)?.rounds ?? [];
  const select = $("round");
  select.replaceChildren(
    ...rounds.map((r) =>
      h("option", { value: r.number, selected: r.number === state.number }, roundLabel(r)),
    ),
  );
  select.disabled = rounds.length === 0;

  const index = rounds.findIndex((r) => r.number === state.number);
  $("prev").disabled = $("streak-prev").disabled = $("gauntlet-prev").disabled = index <= 0;
  $("next").disabled = $("streak-next").disabled = $("gauntlet-next").disabled =
    index < 0 || index >= rounds.length - 1;
}

function roundLabel(round) {
  if (round.played === round.total) return `${round.name} · all played`;
  if (round.played === 0) return `${round.name} · to come`;
  return `${round.name} · ${round.played} of ${round.total} played`;
}

function step(delta) {
  const rounds = seasonFor(state.year)?.rounds ?? [];
  const index = rounds.findIndex((r) => r.number === state.number);
  const next = rounds[index + delta];
  if (next) go(state.year, next.number);
}

// --- rendering ---------------------------------------------------------------

const LOADING_LINES = [
  "Consulting the engines…",
  "Checking the wind at Kardinia Park…",
  "Asking Elo nicely…",
  "Counting Streak's wins and losses…",
  "Reading the ladder upside down…",
  "Recruiting the 19th Man at Adelaide Oval…",
  "Invoking the spirit of old '46'…",
  "Searching for tips as brilliant as Barrie Robran…",
  "Tipping winners is almost as tough as Garry McIntosh…",
  "Our tips don't suffer from the Colliwobbles…",
];
const LOADING_LINE_MS = 2800; // how long each line stays up: longer than FIRST_LOAD_MS
// On the first load the tumbling ball stays up at least this long, so there's time to
// read its line, however fast the data arrives. Later round changes aren't held up.
const FIRST_LOAD_MS = 2500;
let loadingTimer = null;
let loadingSince = 0; // when the current loader appeared
const celebrated = new Set(); // rounds that have had their confetti

function stopLoading() {
  clearInterval(loadingTimer);
  loadingTimer = null;
}

function showAlert(message, retry) {
  stopLoading();
  $("ladder-open").disabled = true;
  $("alert-text").textContent = message;
  $("alert").hidden = false;
  $("games").replaceChildren();
  $("games").setAttribute("aria-busy", "false");
  $("round-head").hidden = true;
  $("round-score").hidden = true;
  $("resting").hidden = true;
  $("round-tally").hidden = true;
  $("retry").onclick = retry;
  $("retry").hidden = !retry;
}

// An address the static site doesn't have: say so, with a way to the current round.
function showNotFound() {
  showAlert("", null);
  $("alert").hidden = true;
  $("not-found").hidden = false;
  state.detail = null; // no round is showing
  state.view = null;
  document.title = "Not found · awful";
  const home = defaultRoute();
  if (home) {
    state.year = home.year;
    state.number = home.number;
    fillControls();
  }
  $("not-found-home").hidden = !home;
  countView();
}

$("not-found-home").addEventListener("click", () => {
  const home = defaultRoute();
  if (home) go(home.year, home.number);
});

// The brand links to the base URL (the current round); a plain click goes there in place.
for (const link of document.querySelectorAll(".brand-home")) {
  link.addEventListener("click", (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const home = defaultRoute();
    if (!home) return; // nothing loaded yet: let the browser follow the link
    event.preventDefault();
    go(home.year, home.number);
  });
}

function showLoading() {
  if (loadingTimer) return; // already tumbling: keep the line that's showing
  $("not-found").hidden = true;
  document.title = TITLE;
  $("alert").hidden = true;
  $("games").setAttribute("aria-busy", "true");
  let index = Math.floor(Math.random() * LOADING_LINES.length); // a different line to start
  const line = h("p", { class: "loader-line" }, LOADING_LINES[index]);
  $("games").replaceChildren(
    h("div", { class: "loader", role: "status", "aria-label": "Loading the round" },
      h("span", { class: "loader-ball", "aria-hidden": "true" }, "🏉"),
      line,
    ),
  );
  $("round-tally").hidden = true;
  loadingSince = performance.now();
  loadingTimer = setInterval(() => {
    index = (index + 1) % LOADING_LINES.length;
    line.textContent = LOADING_LINES[index];
  }, LOADING_LINE_MS);
}

// One burst of confetti for a round where the consensus got every game right.
function celebrate(detail) {
  const key = `${detail.year}-${detail.number}`;
  const consensus = detail.tally?.find((entry) => entry.name === "Consensus");
  const perfect =
    detail.total > 0 && detail.played === detail.total && consensus?.tipped === detail.total && consensus.correct === consensus.tipped;
  if (!perfect || celebrated.has(key) || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  celebrated.add(key);
  const colours = ["#c8102e", "#1e8c4e", "#fbbf15", "#1d1b17", "#4d2004", "#55a862"];
  const bits = Array.from({ length: 72 }, (_, i) =>
    h("span", {
      class: "confetti-bit",
      style: {
        "--x": `${Math.random() * 100}vw`,
        "--d": `${(Math.random() * 0.5).toFixed(2)}s`,
        "--t": `${(2.4 + Math.random() * 1.6).toFixed(2)}s`,
        "--r": `${Math.round(Math.random() * 720 - 360)}deg`,
        "--drift": `${Math.round(Math.random() * 160 - 80)}px`,
        "--c": colours[i % colours.length],
      },
    }),
  );
  const layer = h("div", { class: "confetti", "aria-hidden": "true" }, ...bits);
  document.body.append(layer);
  setTimeout(() => layer.remove(), 4800);
}

function renderResting({ resting: teams, played, total }) {
  const line = $("resting");
  line.hidden = !teams || teams.length === 0;
  line.textContent = line.hidden
    ? ""
    : `Teams that ${played === total ? "didn't" : "won't"} play this round: ${teams.map((team) => team.display).join(", ")}`;
}

// --- the round score, as a scoreboard (R35) -----------------------------------

// One tile per character, like the board's hand-turned numbers; blank tiles hold the space.
function tiles(text, { blank = false, width = 0 } = {}) {
  const chars = blank ? Array.from({ length: Math.max(width, 1) }, () => "0") : [...String(text)];
  return chars.map((c, i) =>
    h("span", { class: `sb-tile${blank ? " is-blank" : ""}`, style: blank ? null : { animationDelay: `${i * 60}ms` } }, c),
  );
}

function scoreRow(label, plate, correct, tipped) {
  const blank = correct === null;
  return [
    h("div", { class: "sb-label" }, label, h("small", {}, plate)),
    h("div", { class: "sb-tiles" }, tiles(correct, { blank, width: 1 }), h("span", { class: "sb-of" }, "of"), tiles(tipped)),
    h(
      "div",
      { class: `sb-pct${blank ? " is-blank" : ""}` },
      tiles(blank ? "" : Math.round((correct / tipped) * 100), { blank, width: 2 }),
      "%",
    ),
  ];
}

// One lamp a game, in the round's order: lit if the consensus got it right.
function lamps(games) {
  return h(
    "div",
    { class: "sb-lamps" },
    games.map((game, i) => {
      const done = game.status === "played" && game.consensus && game.consensus.correct !== null;
      const kind = !done ? "" : game.consensus.correct ? " is-right" : " is-wrong";
      return h("span", { class: `sb-lamp${kind}`, style: { "--i": i } });
    }),
  );
}

// The clock shows the round's next game, or its last one once they've all started.
function setClock(games) {
  const timed = games.filter((game) => /\d/.test(game.time ?? ""));
  const next = timed.find((game) => game.status === "upcoming") ?? timed.at(-1);
  const gable = $("sb-gable");
  let hour = 0;
  let minute = 0;
  if (next) {
    const [, hh, mm = "0", ampm] = /(\d{1,2})(?::(\d{2}))?\s*(am|pm)/i.exec(next.time) ?? [];
    if (hh) {
      hour = (Number(hh) % 12) + (ampm.toLowerCase() === "pm" ? 12 : 0);
      minute = Number(mm);
    }
    const when = `${next.day}, ${next.time}`;
    gable.title = next.status === "upcoming" ? `Next game: ${when}` : `Last game started ${when}`;
  } else gable.removeAttribute("title");
  $("sb-hour").style.transform = `rotate(${(hour % 12) * 30 + minute / 2}deg)`;
  $("sb-minute").style.transform = `rotate(${minute * 6}deg)`;
  return next;
}

// On touch screens, a tap on the scoreboard's roof or base shows its tooltip; a tap
// anywhere else hides it.
document.addEventListener("click", (event) => {
  const board = $("round-score");
  const onFrame = event.target.closest?.(".sb-roof, .sb-cornice, .sb-base");
  if (onFrame && board.contains(onFrame)) board.classList.toggle("show-info");
  else if (!event.target.closest?.(".sb-info")) board.classList.remove("show-info");
});

function renderRoundScore(detail) {
  $("round-score").hidden = false;
  const games = detail.games ?? [];
  const next = setClock(games);
  const consensus = detail.tally?.find((entry) => entry.name === "Consensus");
  const season = detail.season?.tipped ? detail.season : null;
  const started = consensus && consensus.tipped > 0;
  const partial = detail.played < detail.total;
  const seasonText = season
    ? `${season.correct} of ${season.tipped} tips right this season${season.so_far ? " so far" : ""}`
    : "";

  const rows = [
    ...scoreRow("round", partial && started ? "so far" : "tips right", started ? consensus.correct : null, started ? consensus.tipped : detail.total),
    h("div", {}),
    lamps(games),
    ...(season ? scoreRow("season", season.so_far ? "so far" : "tips right", season.correct, season.tipped) : []),
  ];
  // Digits in the longest count and percentage on show, so the tiles can fit a phone.
  const shown = [started ? consensus : { correct: 0, tipped: detail.total }, ...(season ? [season] : [])];
  const digits = Math.max(...shown.map((s) => `${s.correct}${s.tipped}`.length));
  const pctDigits = Math.max(2, ...shown.map((s) => String(Math.round((s.correct / s.tipped) * 100)).length));
  const headline = started
    ? [h("span", { class: "sb-big" }, `awful got ${consensus.correct} of ${consensus.tipped} right!`), h("span", { class: "sb-note" }, seasonText)]
    : [h("span", { class: "sb-big" }, "no results yet"), h("span", { class: "sb-note" }, "The round score appears after the first game")];

  const said = started
    ? `${partial ? "Round so far" : "Round score"}: awful got ${consensus.correct} of ${consensus.tipped} right, ${pct(consensus.correct / consensus.tipped)}.`
    : "No results yet. The round score appears after the first game.";
  const nextSaid = next?.status === "upcoming" ? ` Next game: ${next.day}, ${next.time}.` : "";

  $("round-score-board").replaceChildren(
    h("p", { class: "sr-only" }, `${said}${seasonText ? ` ${seasonText}.` : ""}${nextSaid}`),
    h(
      "div",
      { "aria-hidden": "true" },
      h(
        "div",
        { class: "sb-fixture" },
        h("span", { class: "sb-tab green" }, "awful"),
        h("span", { class: "sb-tab navy" }, detail.name),
        h("span", { class: "sb-dot" }, "·"),
        h("span", { class: "sb-tab navy" }, String(detail.year)),
      ),
      h("div", { class: "sb-rows", style: { "--tally": digits, "--pct": pctDigits } }, rows),
      h("div", { class: "sb-headline" }, headline),
    ),
  );
}

function renderRoundHead(detail) {
  // A season for next year, seen once this year's is over (R5).
  const thisYear = Number(new Intl.DateTimeFormat("en-AU", { timeZone: "Australia/Melbourne", year: "numeric" }).format(new Date()));
  const status = detail.year > thisYear
    ? "next season"
    : detail.played === detail.total
      ? "all played"
      : detail.played
        ? `${detail.played} of ${detail.total} played`
        : "";
  const parts = [plural(detail.total, "game"), detail.span, status].filter(Boolean);
  $("round-title").textContent = `${detail.year} · ${detail.name}`;
  $("round-summary").replaceChildren(parts.join(" · "), detail.custom_weights ? weightsChip() : "");
  $("streak-open").hidden = false;
  $("gauntlet-open").hidden = false;
  $("round-head").hidden = false;
}

function badge(team) {
  // Vertical stripes, left to right, with hard edges between them.
  const stripes = team.colours;
  const step = 100 / stripes.length;
  const gradient = `linear-gradient(90deg, ${stripes
    .map((colour, i) => `${colour} ${i * step}% ${(i + 1) * step}%`)
    .join(", ")})`;
  return h("span", { class: "badge", style: { "--badge-bg": gradient }, "aria-hidden": "true" });
}

function teamSide(team, { winner, loser, game, side }) {
  // The name opens the team's pop-up (R46) once both teams are known.
  const name = game?.form?.[side]
    ? h(
        "button",
        {
          type: "button",
          class: "team-name team-link",
          "aria-haspopup": "dialog",
          "aria-label": `${team.display}: form going into this game`,
        },
        team.display,
      )
    : h("span", { class: "team-name" }, team.display);
  if (name.tagName === "BUTTON") name.addEventListener("click", () => openTeam(game, side));
  return h(
    "div",
    { class: `team${winner ? " is-winner" : ""}${loser ? " is-loser" : ""}` },
    badge(team),
    name,
  );
}

// The "awful engines explain" text, shown while hovering or focusing an engine.
const popover = $("engine-pop");

let activeRow = null; // the engine row the popover is describing

function placePopover(row) {
  const box = row.getBoundingClientRect();
  if (box.bottom < 0 || box.top > window.innerHeight) return hideEngine();
  const size = popover.getBoundingClientRect();
  const left = Math.max(12, Math.min(box.left, window.innerWidth - size.width - 12));
  const below = box.bottom + 8;
  const top = below + size.height > window.innerHeight - 12 ? Math.max(12, box.top - size.height - 8) : below;
  popover.style.left = `${left}px`;
  popover.style.top = `${top}px`;
}

function showEngine(row, name) {
  const rows = state.explanations?.[name];
  if (!rows) return;
  activeRow = row;
  popover.replaceChildren(
    h("h4", { class: "engine-pop-title" }, name),
    h("dl", { class: "engine-pop-rows" }, ...rows.flatMap(([heading, text]) => [h("dt", {}, heading), h("dd", {}, text)])),
  );
  popover.hidden = false;
  // In the top layer, so it shows above the Consensus Weights dialog (a modal).
  if (popover.showPopover && !popover.matches(":popover-open")) popover.showPopover();
  placePopover(row);
}

function hideEngine() {
  activeRow = null;
  if (popover.hidePopover && popover.matches(":popover-open")) popover.hidePopover();
  popover.hidden = true;
}

// Prices at or under this are short: shown in bold, and the longest favourite Streak lists
// (SHORT_PRICE in tipping_odds.py).
const SHORT_PRICE = 1.2;

// A note's text, with each short price ($1.20 or less, as shown) in bold.
function noteParts(note) {
  return note.split(/(\$\d+\.\d\d)/).filter(Boolean).map((part) =>
    /^\$\d+\.\d\d$/.test(part) && Number(part.slice(1)) <= SHORT_PRICE
      ? h("strong", { class: "engine-note-short" }, part)
      : part,
  );
}

function engineRow(engine, total, played) {
  const tip = engine.tip;
  const scored = played && tip && tip.correct !== null;
  const abstained = engine.abstained || !tip;
  const weighting = total > 0 ? h("span", { class: "engine-weighting" }, ` (${pct(engine.weight / total)} weighting)`) : null;
  const text = abstained
    ? h("span", { class: "engine-tip is-none", "aria-label": "no tip" }, "–", weighting)
    : h(
        "span",
        { class: "engine-tip" },
        tip.winner.abbrev,
        tip.margin !== null ? ` by ${plural(Math.round(tip.margin), "point")}` : "",
        weighting,
      );
  const mark = scored
    ? h(
        "span",
        { class: `engine-mark ${tip.correct ? "is-right" : "is-wrong"}`, "aria-label": tip.correct ? "right" : "wrong" },
        tip.correct ? "✓" : "✗",
      )
    : h("span", { class: "engine-mark", "aria-hidden": "true" });
  const name = h(
    "span",
    { class: "engine-name" },
    engine.name,
    engine.note ? h("span", { class: "engine-note" }, ...noteParts(engine.note)) : null,
  );
  return h("li", { class: `engine-row${abstained ? " is-abstain" : ""}` }, name, text, mark);
}

function engineSection(game) {
  if (!game.engines || game.engines.length === 0) return null;
  const total = game.engines.reduce((sum, engine) => sum + engine.weight, 0);
  return h(
    "details",
    { class: "engines" },
    h("summary", {}, game.status === "played" ? "Why did we predict this?" : "Why do we predict this?"),
    h("ul", { class: "engine-list" }, ...game.engines.map((engine) => engineRow(engine, total, game.status === "played"))),
  );
}

// The server's scores are current; the static site's are as they stood when it was built.
function liveChip() {
  if (!STATIC || !state.built) return h("span", { class: "chip chip-live" }, "Live");
  return h("span", { class: "chip chip-snapshot" }, `Score at ${melbourne(state.built, { hour: "numeric", minute: "2-digit" })}`);
}

// A score written the standard way, goals.behinds (points): "9.11 (65)". Points alone
// when the goals and behinds aren't known.
function scoreParts(goals, behinds, points) {
  if (goals === null || goals === undefined || behinds === null || behinds === undefined) {
    return [h("span", { class: "score-pts" }, String(points))];
  }
  return [h("span", { class: "score-gb" }, `${goals}.${behinds}`), h("span", { class: "score-pts" }, `(${points})`)];
}

function gameScore(game, live, decided) {
  const { score } = game;
  const side = (which, goals, behinds, points) => {
    const team = game[which];
    const outcome = !decided || !team ? "" : game.winner?.id === team.id ? " is-winner" : " is-loser";
    return h("span", { class: `score-side score-${which}${outcome}` }, ...scoreParts(goals, behinds, points));
  };
  return h(
    "div",
    { class: `score${live ? " is-live" : ""}` },
    side("home", score.home_goals, score.home_behinds, score.home),
    h("span", { class: "score-dash", "aria-hidden": "true" }, "–"),
    side("away", score.away_goals, score.away_behinds, score.away),
  );
}

// A played game's tip is marked by hand (R58): the tipped margin crossed out and the real
// one written beside it, with the winner's name if the tip was wrong.
function markedMargin(game, tip) {
  const tipped = Math.round(tip.margin);
  const right = tip.correct;
  const spotOn = right && !game.is_draw && tipped === game.margin;
  const correction = spotOn
    ? "spot on!"
    : right
      ? String(game.margin) // 0 for a draw: the stamp says so
      : `${game.winner.display} by\u00a0${game.margin}`;
  return [
    spotOn
      ? h("span", {}, plural(tipped, "point"))
      : h("del", { class: "tip-crossed" }, h("span", { class: "sr-only" }, "tipped "), plural(tipped, "point"), h("span", { class: "sr-only" }, ", actually")),
    " ",
    h("ins", { class: "tip-written" }, correction),
  ];
}

function gameCard(game) {
  const played = game.status === "played";
  const live = game.status === "live";
  const decided = played && !game.is_draw; // a live game has no winner yet
  const home = game.home ? teamSide(game.home, {
    game,
    side: "home",
    winner: decided && game.winner?.id === game.home.id,
    loser: decided && game.winner?.id !== game.home.id,
  }) : h("span", { class: "team team-tbc" }, "TBC");
  const away = game.away ? teamSide(game.away, {
    game,
    side: "away",
    winner: decided && game.winner?.id === game.away.id,
    loser: decided && game.winner?.id !== game.away.id,
  }) : h("span", { class: "team team-tbc" }, "TBC");

  const centre = game.score ? gameScore(game, live, decided) : h("div", { class: "vs" }, "v");

  const tip = game.consensus;
  const marked = played && tip?.correct != null && tip.margin !== null;
  const pill = tip
    ? h(
        "div",
        { class: `tip${marked ? ` is-marked ${tip.correct ? "is-right" : "is-wrong"}` : ""}` },
        h("span", { class: "tip-label" }, "Consensus"),
        // The team's name in full, in capitals: "SYDNEY", not "SYD".
        marked
          ? h("strong", {}, tip.winner.display.toUpperCase(), " by ", ...markedMargin(game, tip))
          : h("strong", {}, tip.winner.display.toUpperCase(), tip.margin !== null ? ` by ${plural(Math.round(tip.margin), "point")}` : ""),
        tip.share !== null && game.consensus_support !== null
          ? h("span", { class: "tip-share" }, `(${pct(tip.share)} certain)`)
          : null,
      )
    : h("div", { class: "tip tip-none" }, "No tip");

  let stamp = null;
  if (played && tip && tip.correct !== null) {
    stamp = game.is_draw // counts as right, so it's in green too
      ? h("span", { class: "stamp-draw" }, "draw", h("span", { class: "sr-only" }, ", counted as right"))
      : tip.correct
      ? h("span", { class: "stamp stamp-right", role: "img", "aria-label": "right" })
      : h("span", { class: "stamp stamp-wrong", role: "img", "aria-label": "wrong" });
  }

  // Every engine that tipped picks the consensus side: say so.
  const voting = (game.engines || []).filter((engine) => !engine.abstained && engine.tip?.winner);
  const unanimous = tip?.winner && voting.length >= 2 && voting.every((engine) => engine.tip.winner.id === tip.winner.id);
  // Green if the unanimous pick was right, red if wrong, light blue while the game is still to be played.
  const agreeTone = !unanimous || !played ? "is-pending" : tip.correct ? "is-right" : "is-wrong";

  return h(
    "article",
    { class: `card card-${game.status}`, "data-id": game.id },
    h(
      "header",
      { class: "card-top" },
      h("time", { datetime: game.start }, game.time),
      h("span", { class: "venue" }, game.venue),
      live ? liveChip() : null,
      unanimous ? h("span", { class: `chip chip-agree ${agreeTone}` }, `All ${voting.length} agree`) : null,
    ),
    h("div", { class: "matchup" }, home, centre, away),
    h("footer", { class: "card-foot" }, pill, stamp),
    engineSection(game),
  );
}

// Opening one "Why do we predict this?" section closes any other open in the list.
function keepOneEngineSectionOpen(event) {
  const opened = event.target;
  if (!(opened instanceof HTMLDetailsElement) || !opened.open) return;
  for (const other of $("games").querySelectorAll("details.engines[open]")) {
    if (other !== opened) other.open = false;
  }
}

function renderGames(games) {
  const container = $("games");
  container.setAttribute("aria-busy", "false");
  if (games.length === 0) {
    container.replaceChildren(h("p", { class: "empty" }, "No footy this round. Go kick the footy in the park."));
    return;
  }
  const days = [];
  for (const game of games) {
    let day = days[days.length - 1];
    if (!day || day.label !== game.day) {
      day = { label: game.day, games: [] };
      days.push(day);
    }
    day.games.push(game);
  }
  container.replaceChildren(
    ...days.map((day) =>
      h(
        "section",
        { class: "day" },
        h("h3", { class: "day-label" }, day.label),
        h("div", { class: "day-games" }, ...day.games.map(gameCard)),
      ),
    ),
  );
}

function renderTally(tally) {
  const footer = $("round-tally");
  if (!tally || tally.length === 0) {
    footer.hidden = true;
    return;
  }
  footer.hidden = false;
  footer.replaceChildren(
    h("span", { class: "tally-label" }, "Tips this round"),
    ...tally.map((entry) =>
      h(
        "span",
        { class: `tally-chip${entry.best ? " is-best" : ""}${entry.name === "Consensus" ? " is-consensus" : ""}` },
        h("span", { class: "tally-name" }, entry.name),
        h("strong", {}, `${entry.correct}/${entry.tipped}`),
      ),
    ),
  );
}

// --- ladder -------------------------------------------------------------

const ladderDialog = $("ladder-dialog");

// A predicted table (R36) has no scores, so it leaves out For, Agst and %.
function ladderTable(rows, { predicted = false } = {}) {
  const labels = predicted ? ["#", "Team", "P", "W", "L", "D", "Pts"] : ["#", "Team", "P", "W", "L", "D", "For", "Agst", "%", "Pts"];
  const head = labels.map((label) =>
    h("th", { scope: "col", class: label === "For" || label === "Agst" ? "col-scores" : "" }, label),
  );
  return h(
    "table",
    { class: "ladder-table" },
    h("thead", {}, h("tr", {}, ...head)),
    h(
      "tbody",
      {},
      ...rows.map((row) =>
        h(
          "tr",
          {},
          h("td", {}, String(row.position)),
          h(
            "td",
            { class: "team-cell" },
            badge(row.team),
            h("span", { class: "team-name-full" }, row.team.display),
            h("span", { class: "team-name-short" }, row.team.abbrev),
          ),
          h("td", {}, String(row.played)),
          h("td", {}, String(row.wins)),
          h("td", {}, String(row.losses)),
          h("td", {}, String(row.draws)),
          ...(predicted
            ? []
            : [
                h("td", { class: "col-scores" }, row.points_for.toLocaleString("en-AU")),
                h("td", { class: "col-scores" }, row.points_against.toLocaleString("en-AU")),
                h("td", {}, row.percentage === null ? "–" : row.percentage.toFixed(1)),
              ]),
          h("td", { class: "pts" }, String(row.points)),
        ),
      ),
    ),
  );
}

// Centre the ladder by pinning its top-left corner, so resizing it from the bottom-right
// corner grows it towards the pointer rather than in both directions. It keeps the size
// the user gave it until the page is reloaded.
function placeLadder() {
  const { width, height } = ladderDialog.getBoundingClientRect();
  const margin = 12;
  ladderDialog.style.setProperty("--ladder-left", `${Math.max(margin, (innerWidth - width) / 2)}px`);
  ladderDialog.style.setProperty("--ladder-top", `${Math.max(margin, (innerHeight - height) / 2)}px`);
}
window.addEventListener("resize", () => {
  if (ladderDialog.open) placeLadder();
});

let ladderRequest = 0; // the latest opening: answers to earlier ones are ignored

async function openLadder() {
  if (state.year === null || state.number === null) return; // the Opening Round is 0
  const { year, number, weights } = state;
  const request = ++ladderRequest;
  $("ladder-title").textContent = `${year} · Premiership table`;
  $("ladder-label").textContent = "";
  $("ladder-banner").hidden = true;
  $("ladder-body").replaceChildren(h("p", { class: "ladder-loading" }, "Tallying the premiership…"));
  ladderDialog.showModal();
  placeLadder();
  try {
    let data = await api(`api/ladder/${year}/${number}`);
    // A predicted table depends on the weights: with the reader's, tip it in the browser.
    const custom = data.predicted && weights;
    if (custom) {
      const tipped = customLadder(await allTips(), weights, year, number);
      const games = `${tipped.tipped} game${tipped.tipped === 1 ? "" : "s"}`;
      data = { ...data, rows: tipped.rows, label: `${data.after} · ${games} tipped with your weights` };
    }
    if (request !== ladderRequest) return;
    $("ladder-title").textContent = `${data.year} · ${data.predicted ? "Predicted table" : "Premiership table"}`;
    $("ladder-label").replaceChildren(data.label, custom ? weightsChip() : "");
    $("ladder-banner-text").textContent = custom ? "If every game goes as your weights tip" : "If every game goes as awful tips";
    $("ladder-banner").hidden = !data.predicted;
    $("ladder-body").replaceChildren(ladderTable(data.rows, { predicted: data.predicted }));
  } catch (error) {
    if (request !== ladderRequest) return;
    $("ladder-body").replaceChildren(h("p", { class: "ladder-error" }, error.message));
  }
}

// --- consensus weights: the reader's own, kept in this browser (R47) -----------------

const WEIGHTS_KEY = "awful-weights";
const weightsDialog = $("weights-dialog");

// The reader's weights, or null to use awful's (each round's, as the server sends them).
// Engines added since they were saved count for nothing; engines since retired are dropped.
function loadWeights() {
  if (!state.saved) return null;
  try {
    const stored = JSON.parse(localStorage.getItem(WEIGHTS_KEY) || "null");
    if (!stored || typeof stored !== "object") return null;
    const weights = {};
    for (const name of Object.keys(state.saved)) {
      const value = Number(stored[name] ?? 0);
      weights[name] = Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : 0;
    }
    return weights; // all at 0% is allowed: then every engine counts equally
  } catch {
    return null; // unreadable, or storage is off (private browsing)
  }
}

function saveWeights(weights) {
  state.weights = weights;
  try {
    if (weights) localStorage.setItem(WEIGHTS_KEY, JSON.stringify(weights));
    else localStorage.removeItem(WEIGHTS_KEY);
  } catch {
    // storage is off: the weights last until the page is closed
  }
  showWeightsButton();
}

// "Your weights": shown wherever the reader's weights are in use; a click opens the dialog.
function weightsChip() {
  return h("button", { type: "button", class: "chip chip-custom", "data-weights-open": "" }, "Your weights");
}

function showWeightsButton() {
  const button = $("weights-open");
  button.disabled = !state.saved;
  button.classList.toggle("is-custom", Boolean(state.weights));
  $("menu-open").classList.toggle("is-custom", Boolean(state.weights)); // seen while closed
}

// The consensus of a game's engine tips, worked out exactly as awful.engines.base.consensus
// does: a weighted vote, ties to the side whose backers predict the bigger average margin,
// then to the home team; the margin blends every engine's margin from the home side.
function combine(game, weights) {
  const homeId = game.home?.id;
  const tips = (game.engines || []).filter((e) => !e.abstained && e.tip?.winner);
  if (!tips.length || homeId === undefined) return null;
  let weight = Object.fromEntries(tips.map((e) => [e.name, weights[e.name] ?? 0]));
  const equal = !Object.values(weight).some((w) => w); // nothing carries weight: equal votes
  if (equal) weight = Object.fromEntries(tips.map((e) => [e.name, 1]));
  const votes = new Map(); // team id -> weight behind it, in the engines' order
  const sums = new Map(); // team id -> [weighted margin sum, weight sum]
  for (const e of tips) {
    const id = e.tip.winner.id;
    votes.set(id, (votes.get(id) ?? 0) + weight[e.name]);
    if (e.tip.margin !== null && weight[e.name] > 0) {
      const sum = sums.get(id) ?? [0, 0];
      sum[0] += e.tip.margin * weight[e.name];
      sum[1] += weight[e.name];
      sums.set(id, sum);
    }
  }
  const rank = (id) => {
    const sum = sums.get(id);
    return [Math.round(votes.get(id) * 1e9) / 1e9, sum ? sum[0] / sum[1] : 0, id === homeId ? 1 : 0];
  };
  const ahead = (a, b) => {
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] > b[i];
    return false;
  };
  let winner = null;
  for (const id of votes.keys()) if (winner === null || ahead(rank(id), rank(winner))) winner = id;
  const all = [...votes.values()].reduce((a, b) => a + b, 0);

  let margin = null;
  if (tips.some((e) => e.tip.margin !== null)) {
    const total = sum(equal ? weight : weights);
    const signed = tips
      .filter((e) => e.tip.margin !== null)
      .reduce((sum, e) => sum + weight[e.name] * e.tip.margin * (e.tip.winner.id === homeId ? 1 : -1), 0);
    const home = state.rules.home_adjustment + (state.rules.margin_scale * signed) / total;
    margin = Math.max(state.rules.close_margin, winner === homeId ? home : -home);
  }
  const team = tips.find((e) => e.tip.winner.id === winner).tip.winner;
  const share = tips.length > 1 ? votes.get(winner) / all : null;
  const correct = game.status === "played" ? game.is_draw || game.winner?.id === winner : null;
  return { winner: team, margin, correct, share };
}

// Correct and tipped counts for the consensus and each engine over played games, as
// awful.roundinfo._tally works them out.
function tallyOf(games) {
  const names = ["Consensus", ...(games.find((g) => g.engines?.length)?.engines.map((e) => e.name) ?? [])];
  if (names.length === 1) return [];
  const counts = new Map(names.map((name) => [name, [0, 0]]));
  for (const game of games) {
    if (game.status !== "played" || !game.engines?.length) continue;
    const tips = [["Consensus", game.consensus], ...game.engines.map((e) => [e.name, e.abstained ? null : e.tip])];
    for (const [name, tip] of tips) {
      if (!tip || !counts.has(name)) continue;
      counts.get(name)[0] += tip.correct ? 1 : 0;
      counts.get(name)[1] += 1;
    }
  }
  const used = [...counts].filter(([, [, tipped]]) => tipped);
  if (!used.length) return [];
  const best = Math.max(...used.map(([, [correct, tipped]]) => correct / tipped));
  return used.map(([name, [correct, tipped]]) => ({ name, correct, tipped, best: correct / tipped >= best }));
}

// A round as it would look with `weights`: every game's consensus and engine weightings,
// and the round tally. The season tally stays as awful tipped it.
function withWeights(detail, weights) {
  const games = detail.games.map((game) => {
    if (!game.engines?.length) return game;
    // Heaviest first; ties in awful's own engine order (the saved weights come in it).
    const order = Object.keys(state.saved ?? weights);
    const engines = game.engines
      .map((e) => ({ ...e, weight: weights[e.name] ?? 0 }))
      .sort((a, b) => b.weight - a.weight || order.indexOf(a.name) - order.indexOf(b.name));
    const view = { ...game, engines };
    const tip = combine(view, weights);
    return { ...view, consensus: tip, consensus_support: tip?.share ?? null };
  });
  const season = tipsData ? seasonTally(tipsData, weights, detail.year, detail.number) : detail.season;
  const streak = tipsData ? roundStreak(tipsData, weights, detail) : null; // null until the tips arrive
  if (!tipsData) loadTipsThenRender();
  return { ...detail, games, tally: tallyOf(games), season, streak, custom_weights: true };
}

// --- every game's engine tips, for views that span many rounds (R47) ---------

let tipsData = null; // api/tips, shaped like round games so combine() can use them
let tipsLoading = null;

function allTips() {
  if (!tipsLoading) {
    const loading = api("api/tips")
      .then((body) => {
        const tips = shapeTips(body);
        if (tipsLoading === loading) tipsData = tips; // unless the data has changed since
        return tips;
      })
      .catch((error) => {
        if (tipsLoading === loading) tipsLoading = null;
        throw error;
      });
    tipsLoading = loading;
  }
  return tipsLoading;
}

// The season tally needs every game, so the round shows awful's figure until they arrive.
function loadTipsThenRender() {
  allTips()
    .then(() => state.weights && state.detail && render(state.detail))
    .catch(() => {}); // keep awful's season tally if the tips can't be fetched
}

function shapeTips(body) {
  const games = body.games.map(([id, year, round, homeId, awayId, hscore, ascore, played, tips, short, start, minutes]) => {
    const draw = played && hscore === ascore;
    const winnerId = !played || draw ? null : hscore > ascore ? homeId : awayId;
    return {
      id,
      year,
      round,
      homeId,
      awayId,
      hscore,
      ascore,
      played,
      short: Boolean(short), // the bookmakers' favourite is short enough for Streak
      start,
      siren: start + minutes * 60, // when a played game finished
      status: played ? "played" : "upcoming",
      is_draw: draw,
      home: { id: homeId },
      winner: winnerId === null ? null : { id: winnerId },
      engines: body.engines.map((name, i) => ({
        name,
        abstained: tips[i] === null,
        tip: tips[i] === null ? null : { winner: { id: tips[i][0] ? homeId : awayId }, margin: tips[i][1] },
      })),
    };
  });
  const byYear = new Map();
  for (const game of games) {
    if (!byYear.has(game.year)) byYear.set(game.year, []);
    byYear.get(game.year).push(game);
  }
  return { ...body, byYear };
}

// Python's round(x, 1): halves go to the even digit.
function round1(x) {
  const scaled = x * 10;
  const floor = Math.floor(scaled);
  const diff = scaled - floor;
  const n = diff > 0.5 || (diff === 0.5 && floor % 2 === 1) ? floor + 1 : floor;
  return n / 10;
}

// The consensus's season tally through round `number`, as awful.roundinfo.season_score.
function seasonTally(tips, weights, year, number) {
  let correct = 0;
  let tipped = 0;
  for (const game of tips.byYear.get(year) ?? []) {
    if (!game.played || game.round > number) continue;
    const tip = combine(game, weights);
    if (!tip) continue;
    tipped += 1;
    if (tip.correct) correct += 1;
  }
  if (!tipped) return null;
  const season = tips.seasons[String(year)];
  return { correct, tipped, so_far: season.in_progress || season.last_round > number };
}

// A season's running Streak total and free hits (R54), as awful.streak_run.streak_run.
function streakRun(games, weights) {
  const run = { total: 0, best: 0, freeHits: new Set(), totals: new Map() };
  let waiting = false; // on a free hit that hasn't been played
  let siren = 0; // the final siren of the last game it got wrong
  for (const game of games) {
    const free = run.total === 0 && !waiting && game.start >= siren;
    if (!game.played) {
      if (free) {
        run.freeHits.add(game.id);
        waiting = true;
      }
      continue;
    }
    const tip = combine(game, weights);
    if (tip) {
      if (free) run.freeHits.add(game.id);
      if (free || isSafe(shownPercent(tip.share), game.short)) {
        if (tip.correct) {
          run.total += 1;
          run.best = Math.max(run.best, run.total);
        } else {
          run.total = 0;
          waiting = false;
          siren = Math.max(siren, game.siren);
        }
      }
    }
    run.totals.set(game.id, run.total);
  }
  return run;
}

// The Streak total as of a round, and its free hits, shaped as the server sends them.
function roundStreak(tips, weights, detail) {
  const run = streakRun(tips.byYear.get(detail.year) ?? [], weights);
  const here = (tips.byYear.get(detail.year) ?? []).filter((game) => game.round === detail.number);
  const latest = here.filter((game) => game.played).at(-1);
  return {
    total: latest ? run.totals.get(latest.id) : run.total,
    free_hits: here.filter((game) => run.freeHits.has(game.id)).map((game) => game.id),
  };
}

// awful's tipping record with `weights` (as awful.results.season_results): the same
// seasons as `server`, whose Best Team column doesn't depend on the weights.
function customResults(tips, weights, server) {
  const seasons = server.seasons.map((s) => {
    let correct = 0;
    let games = 0;
    for (const game of tips.byYear.get(s.year) ?? []) {
      if (!game.played) continue;
      const tip = combine(game, weights);
      if (!tip) continue;
      games += 1;
      if (tip.correct) correct += 1;
    }
    const best_streak = streakRun(tips.byYear.get(s.year) ?? [], weights).best;
    return { ...s, correct, games, percentage: games ? round1((100 * correct) / games) : 0, best_streak };
  });
  const correct = seasons.reduce((sum, s) => sum + s.correct, 0);
  const games = seasons.reduce((sum, s) => sum + s.games, 0);
  const total = server.total && {
    ...server.total,
    correct,
    games,
    percentage: games ? round1((100 * correct) / games) : 0,
    best_streak: Math.max(0, ...seasons.map((s) => s.best_streak)),
  };
  return { ...server, seasons, total };
}

// The predicted ladder after round `number` with `weights`, as awful.predicted.ladder_after:
// played games count as they happened, games still to play as the consensus tips them.
function customLadder(tips, weights, year, number) {
  const rows = new Map();
  const row = (id) => {
    if (!rows.has(id)) rows.set(id, { id, wins: 0, losses: 0, draws: 0, pf: 0, pa: 0, margin: 0 });
    return rows.get(id);
  };
  let tipped = 0;
  for (const game of tips.byYear.get(year) ?? []) {
    const home = row(game.homeId);
    const away = row(game.awayId);
    if (game.round > number) continue;
    if (!game.played) {
      const tip = combine(game, weights);
      if (!tip) continue;
      tipped += 1;
      const winner = tip.winner.id === game.homeId ? home : away;
      const loser = winner === home ? away : home;
      winner.wins += 1;
      loser.losses += 1;
      winner.margin += tip.margin ?? 0;
      loser.margin -= tip.margin ?? 0;
      continue;
    }
    for (const [side, scored, conceded] of [[home, game.hscore, game.ascore], [away, game.ascore, game.hscore]]) {
      if (scored > conceded) side.wins += 1;
      else if (scored < conceded) side.losses += 1;
      else side.draws += 1;
      side.pf += scored;
      side.pa += conceded;
    }
  }
  const { win, draw } = tips.points;
  const entries = [...rows.values()].map((r) => ({
    ...r,
    points: r.wins * win + r.draws * draw,
    pct: r.pa === 0 ? (r.pf ? Infinity : 0) : (100 * r.pf) / r.pa,
    name: tips.teams[String(r.id)].name,
  }));
  // Points, percentage, net predicted margin, then name (compared as Python compares str).
  entries.sort((a, b) => b.points - a.points || b.pct - a.pct || b.margin - a.margin || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  return {
    tipped,
    rows: entries.map((e, i) => ({
      position: i + 1,
      team: tips.teams[String(e.id)],
      played: e.wins + e.losses + e.draws,
      wins: e.wins,
      losses: e.losses,
      draws: e.draws,
      points_for: null,
      points_against: null,
      percentage: null,
      points: e.points,
    })),
  };
}

const sum = (weights) => Object.values(weights).reduce((a, b) => a + b, 0);

// Whole percentages adding up to `total`: each rounded down, then the leftover points go
// to the largest remainders.
function whole(exact, total) {
  const names = Object.keys(exact);
  const result = Object.fromEntries(names.map((n) => [n, Math.floor(exact[n])]));
  let left = total - names.reduce((sum, n) => sum + result[n], 0);
  const remainder = (n) => exact[n] - Math.floor(exact[n]);
  for (const n of [...names].sort((a, b) => remainder(b) - remainder(a))) {
    if (left <= 0) break;
    result[n] += 1;
    left -= 1;
  }
  return result;
}

// The weights the sliders show: the reader's, else awful's saved weights as whole
// percentages totalling 100.
function currentWeights() {
  if (state.weights) return state.weights;
  const total = Object.values(state.saved).reduce((a, b) => a + b, 0) || 1;
  return whole(Object.fromEntries(Object.entries(state.saved).map(([n, w]) => [n, (w * 100) / total])), 100);
}

// Random whole-percentage weights for `names`, totalling exactly 100. Up to a third of
// the engines (rounded down) get 0%; every other engine gets at least 1%.
function randomWeights(names, random = Math.random) {
  const zeros = Math.floor(random() * (Math.floor(names.length / 3) + 1));
  const shuffled = [...names];
  for (let i = shuffled.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
  }
  const live = shuffled.slice(zeros);
  // 1% each, then the rest shared out in random proportions (exponential draws make every
  // split equally likely).
  const draws = Object.fromEntries(live.map((n) => [n, -Math.log(1 - random())]));
  const total = sum(draws) || 1;
  const rest = 100 - live.length;
  const shares = whole(Object.fromEntries(live.map((n) => [n, (draws[n] * rest) / total])), rest);
  return Object.fromEntries(names.map((n) => [n, live.includes(n) ? shares[n] + 1 : 0]));
}

let weightsOrder = []; // engine names, heaviest saved weight first, fixed while open
let redraw = 0; // a pending re-render of the round

// Points not given to any engine: lowering a slider frees them, raising one uses them up.
function unassigned(weights) {
  return Math.max(0, 100 - Math.round(sum(weights)));
}

function weightRows(weights) {
  const left = unassigned(weights);
  $("weights-unassigned").textContent = `${left}%`;
  $("weights-foot").classList.toggle("has-unassigned", left > 0);
  $("weights-status").textContent = sum(weights) === 0
    ? "Every engine is at 0%, so they all count equally."
    : left > 0
      ? "Engines count in proportion to their share; unassigned points count for nothing."
      : "";
  $("weights-reset").disabled = !state.weights;
  for (const name of weightsOrder) {
    const row = weightsDialog.querySelector(`[data-engine="${CSS.escape(name)}"]`);
    const value = Math.round(weights[name] ?? 0);
    const slider = row.querySelector("input");
    slider.value = value;
    slider.style.setProperty("--fill", `${value}%`);
    slider.style.setProperty("--cap", `${value + left}%`); // how far it can go
    slider.setAttribute("aria-valuetext", `${value}%, ${left}% unassigned`);
    row.querySelector("output").textContent = `${value}%`;
    row.classList.toggle("is-zero", value === 0);
  }
}

function openWeights() {
  if (!state.saved) return;
  weightsOrder = Object.keys(state.saved).sort((a, b) => state.saved[b] - state.saved[a]);
  const explain = state.explanations ?? {};
  $("weights-body").replaceChildren(
    ...weightsOrder.map((name) => {
      const id = `weight-${name.replace(/\W+/g, "-").toLowerCase()}`;
      const idea = explain[name]?.find(([heading]) => heading === "Idea")?.[1];
      const slider = h("input", { type: "range", min: "0", max: "100", step: "1", id, class: "weight-slider" });
      slider.addEventListener("input", () => moveWeight(name, Number(slider.value)));
      // Hovering over the engine's name, or reaching its slider from the keyboard, shows
      // how it works (its `awful engines explain` text).
      const title = h("span", { class: "weight-title" }, name);
      title.addEventListener("mouseenter", () => showEngine(title, name));
      title.addEventListener("mouseleave", hideEngine);
      slider.addEventListener("focus", () => slider.matches(":focus-visible") && showEngine(title, name));
      slider.addEventListener("blur", hideEngine);
      return h(
        "div",
        { class: "weight-row", "data-engine": name },
        h("label", { class: "weight-name", for: id }, title, idea ? h("span", { class: "weight-idea" }, idea) : null),
        slider,
        h("output", { class: "weight-value", for: id }),
      );
    }),
  );
  weightRows(currentWeights());
  weightsDialog.showModal();
}

// Set one engine's weight, no higher than its own plus the unassigned points; the other
// engines keep theirs.
function moveWeight(name, value) {
  const weights = { ...currentWeights() };
  const cap = (weights[name] ?? 0) + unassigned(weights);
  weights[name] = Math.min(value, cap);
  saveWeights(weights);
  weightRows(weights); // also pulls the thumb back to the cap
  cancelAnimationFrame(redraw);
  redraw = requestAnimationFrame(() => state.detail && render(state.detail));
}

function randomiseWeights() {
  const weights = randomWeights(Object.keys(state.saved));
  saveWeights(weights);
  weightRows(weights);
  if (state.detail) render(state.detail);
}

function resetWeights() {
  saveWeights(null);
  weightRows(currentWeights());
  if (state.detail) render(state.detail);
}

$("weights-open").addEventListener("click", openWeights);
$("weights-close").addEventListener("click", () => weightsDialog.close());
weightsDialog.addEventListener("close", hideEngine);
// Keep the explanation beside its engine as the dialog's list scrolls.
$("weights-body").addEventListener("scroll", () => activeRow && placePopover(activeRow), { passive: true });
$("weights-reset").addEventListener("click", resetWeights);
$("weights-random").addEventListener("click", randomiseWeights);
weightsDialog.addEventListener("click", (event) => {
  if (event.target === weightsDialog) weightsDialog.close(); // a click on the backdrop
});
document.addEventListener("click", (event) => {
  if (!event.target.closest?.("[data-weights-open]")) return;
  for (const open of document.querySelectorAll("dialog[open]")) open.close(); // one at a time
  openWeights();
});

// --- team: a team's form going into a game (R46) ------------------------------

const teamDialog = $("team-dialog");
const ordinal = (n) => {
  const tail = n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${n}${tail}`;
};
// "7–9", or "7–9–1" with a draw: wins, losses, draws.
const wld = (r) => `${r.wins}–${r.losses}${r.draws ? `–${r.draws}` : ""}`;

function recordWords(r) {
  const parts = [plural(r.wins, "win"), `${r.losses} loss${r.losses === 1 ? "" : "es"}`];
  if (r.draws) parts.push(plural(r.draws, "draw"));
  return parts.join(", ");
}

// A stat: a small label, a big figure, a line of detail and, for a record, a win-rate bar.
function statTile(label, figure, detail, { rate = null, empty = false } = {}) {
  return h(
    "section",
    { class: `stat${empty ? " is-empty" : ""}` },
    h("h3", { class: "stat-label" }, label),
    h("p", { class: "stat-figure" }, ...figure),
    h("p", { class: "stat-detail" }, ...[detail].flat()),
    rate === null
      ? null
      : h(
          "div",
          { class: "stat-bar", role: "presentation" },
          h("span", { style: { width: `${rate}%`, "--bar": `color-mix(in oklch, var(--good) ${Math.round(rate)}%, var(--fire))` } }),
        ),
  );
}

function recordTile(label, record, where, since, never) {
  if (!record.played) return statTile(label, ["–"], never, { empty: true });
  return statTile(
    label,
    [`${Math.round(record.win_rate)}%`, h("small", {}, ` ${wld(record)}`)],
    `${recordWords(record)} ${where} since ${since}`,
    { rate: record.win_rate },
  );
}

function ladderTile(form, year) {
  const l = form.ladder;
  if (!l) return statTile("Ladder", ["–"], `No games yet in ${year}`, { empty: true });
  const bits = [`${wld(l)}`, plural(l.points, "pt"), l.percentage === null ? null : `${l.percentage.toFixed(1)}%`];
  return statTile(
    "Ladder",
    [ordinal(l.position), h("small", {}, ` of ${l.of}`)],
    [bits.filter(Boolean).join(" · "), h("br"), form.ladder_label],
  );
}

// Results from the team's side, newest first. Against one opponent the opponent's name
// would repeat on every row, so meetings lead with the round instead.
function resultList(results, year, { opponent = true, empty }) {
  if (results.length === 0) return h("p", { class: "recent-empty muted" }, empty);
  const words = { W: "Won", L: "Lost", D: "Drew" };
  const when = (r) => `${r.round}${r.year !== year ? `, ${r.year}` : ""}`;
  return h(
    "ol",
    { class: "recent" },
    ...results.map((r) =>
      h(
        "li",
        { class: `recent-row is-${r.result.toLowerCase()}${opponent ? "" : " no-badge"}` },
        h("span", { class: "recent-result", "aria-label": words[r.result] }, r.result),
        opponent && r.opponent ? badge(r.opponent) : null,
        h(
          "span",
          { class: "recent-main" },
          h("strong", {}, opponent ? `v ${r.opponent ? r.opponent.display : "?"}` : when(r)),
          h("span", { class: "recent-meta" }, opponent ? `${when(r)} · ${r.venue}` : r.venue),
        ),
        // The team's score above its opponent's, each as goals.behinds (points).
        h(
          "span",
          { class: "recent-score" },
          h("span", { class: "recent-for" }, ...scoreParts(r.shots_for?.[0], r.shots_for?.[1], r.points_for)),
          h("span", { class: "recent-against" }, ...scoreParts(r.shots_against?.[0], r.shots_against?.[1], r.points_against)),
        ),
      ),
    ),
  );
}

function openTeam(game, side) {
  const team = game[side];
  const form = game.form[side];
  const detail = state.detail;
  const since = detail.records_since;
  $("team-badge").replaceChildren(badge(team));
  $("team-title").textContent = team.display;
  $("team-label").textContent = `v ${form.opponent.display} · ${game.venue} · ${detail.name}, ${detail.year}`;
  teamDialog.style.setProperty("--team-colour", team.colours[0]);
  const recentTitle = form.season_only ? "This season so far" : form.recent.length > 1 ? `Last ${form.recent.length} games` : "Last game";
  $("team-body").replaceChildren(
    h(
      "div",
      { class: "stats" },
      ladderTile(form, detail.year),
      recordTile("v Opponent", form.against, `v ${form.opponent.display}`, since, `First meeting since ${since}`),
      recordTile("At the ground", form.ground, `at ${game.venue}`, since, `First game here since ${since}`),
    ),
    h("h3", { class: "recent-title" }, form.recent.length ? recentTitle : "Recent games"),
    resultList(form.recent, detail.year, { empty: `No games yet in ${detail.year}.` }),
    h("h3", { class: "recent-title" }, "Head-to-Head"),
    resultList(form.meetings, detail.year, {
      opponent: false,
      empty: `No meetings with ${form.opponent.display} since ${since}.`,
    }),
    h("p", { class: "team-note muted" }, "As things stood before this game. Finals count in every record."),
  );
  if (!teamDialog.open) teamDialog.showModal();
  $("team-body").scrollTop = 0;
}

$("team-close").addEventListener("click", () => teamDialog.close());
teamDialog.addEventListener("click", (event) => {
  if (event.target === teamDialog) teamDialog.close(); // a click on the backdrop
});

// --- results: awful's tipping record (R44), the same whichever round is shown --------

const resultsDialog = $("results-dialog");
let resultsData = null; // the record only changes when new results arrive, so keep it

function resultsTable(data) {
  const best = Math.max(...data.seasons.map((s) => s.percentage));
  // Grade each bar from fire engine red (worst season) to green (best). A season still being
  // played sits on the same scale but doesn't stretch it.
  const finished = data.seasons.filter((s) => !s.in_progress);
  const scale = (finished.length ? finished : data.seasons).map((s) => s.percentage);
  const [low, high] = [Math.min(...scale), Math.max(...scale)];
  const grade = (percentage) => {
    const t = high > low ? Math.min(1, Math.max(0, (percentage - low) / (high - low))) : 1;
    return `color-mix(in oklch, var(--good) ${Math.round(t * 100)}%, var(--fire))`;
  };
  const bar = (percentage, colour) =>
    h(
      "div",
      { class: "results-bar", role: "presentation" },
      h("span", { style: { width: `${percentage}%`, "--bar": colour } }),
    );
  // The team on top of the ladder that season, with its record in a tooltip.
  const topBadge = (top) => {
    if (!top) return h("span", { class: "muted" }, "–");
    const draws = top.draws ? ` and ${plural(top.draws, "draw")}` : "";
    const tip = `${top.team.display}, ${plural(top.wins, "win")}${draws} from ${plural(top.played, "game")}`;
    return h(
      "span",
      { class: "top-team has-tip tip-start", tabindex: "0", role: "img", "aria-label": tip, "data-tip": tip },
      badge(top.team),
    );
  };
  // The best anyone tipped that season (R55): undefined in the total row, null if unknown.
  const bestTipping = (percentage) => {
    if (percentage === undefined) return null;
    return percentage === null ? "–" : `${percentage.toFixed(1)}%`;
  };
  const row = (label, s, extra = {}, colour = grade(s.percentage), top = s.top) =>
    h(
      "tr",
      extra,
      h("td", {}, ...label),
      h("td", { class: "top-cell" }, top === undefined ? null : topBadge(top)),
      h(
        "td",
        { class: "tipped-cell" },
        h(
          "span",
          { class: "tipped" },
          h("span", { class: "tally" }, `${s.correct.toLocaleString("en-AU")} / ${s.games.toLocaleString("en-AU")}`),
          " ",
          h("span", { class: "pct" }, `${s.percentage.toFixed(1)}%`),
        ),
      ),
      h("td", { class: "best-tipping" }, bestTipping(s.best_tipping)),
      h("td", { class: "best-streak" }, String(s.best_streak)),
      h("td", { class: "bar-cell" }, bar(s.percentage, colour)),
    );
  const labels = ["Season", "Best Team", "awful", "Best Tipper", "Best Streak", ""];
  return h(
    "table",
    { class: "ladder-table results-table" },
    h("thead", {}, h("tr", {}, ...labels.map((label) => h("th", { scope: "col" }, label)))),
    h(
      "tbody",
      {},
      ...data.seasons.map((s) =>
        row(
          [String(s.year), ...(s.in_progress ? [h("span", { class: "so-far" }, "so far")] : [])],
          s,
          { class: s.percentage === best ? "is-best" : !s.in_progress && s.percentage === low ? "is-worst" : "" },
        ),
      ),
    ),
    data.total ? h("tfoot", {}, row(["All"], data.total, {}, "var(--total)")) : null,
  );
}

const RESULTS_LABEL = $("results-label").textContent;
const RESULTS_NOTE = $("results-note").textContent;
const BEST_NOTE =
  "Best Tipper is the best tipping record we could find for the season, so it's approximate. " +
  "Best Streak is the most Streak tips awful got right in a row, free hits included.";

// --- Streak -----------------------------------------------------------------------

// With betting odds, a game makes the Streak list when awful is at least this sure of it
// and the bookmakers' favourite is at the short price or shorter. Without odds, only
// games awful is 100% sure of (as shown, rounded) make it.
const STREAK_SUPPORT = 0.9;
const streakDialog = $("streak-dialog");

const shownPercent = (share) => Math.round((share ?? 0) * 100);

// Whether Streak lists a game awful is `sure` percent of, by the rule in use.
function isSafe(sure, short) {
  return state.odds ? sure >= STREAK_SUPPORT * 100 && short : sure === 100;
}

const isFreeHit = (detail, game) => Boolean(detail.streak?.free_hits.includes(game.id));

function streakGames(detail) {
  return detail.games.filter((game) => {
    if (!game.consensus?.winner) return false;
    const short = game.odds && Math.min(game.odds.home, game.odds.away) <= state.shortPrice;
    return isFreeHit(detail, game) || isSafe(shownPercent(game.consensus_support), short);
  });
}

function streakTeam(team, tipped) {
  return tipped ? h("strong", { class: "streak-tipped" }, team.display) : h("span", {}, team.display);
}

function streakRow(game, freeHit) {
  const winner = game.consensus.winner.id;
  const correct = game.status === "played" ? game.consensus.correct : null;
  const price = (value) => `$${value.toFixed(2)}`;
  return h(
    "li",
    { class: "streak-row" },
    h(
      "span",
      { class: "streak-match" },
      streakTeam(game.home, game.home.id === winner),
      h("span", { class: "streak-v" }, " v "),
      streakTeam(game.away, game.away.id === winner),
      freeHit ? h("span", { class: "chip streak-free" }, "Free hit") : null,
    ),
    state.odds
      ? h("span", { class: "streak-odds" }, game.odds ? `${price(game.odds.home)} v ${price(game.odds.away)}` : "–")
      : null,
    h("span", { class: "streak-sure" }, pct(game.consensus_support)),
    correct === null
      ? h("span", { class: "streak-mark", "aria-hidden": "true" })
      : h(
          "span",
          { class: `streak-mark ${correct ? "is-right" : "is-wrong"}`, "aria-label": correct ? "right" : "wrong" },
          correct ? "✓" : "✗",
        ),
  );
}

// Why Streak has nothing to go on: no betting odds for any of the round's games.
function missingOdds(timing) {
  const command = h("code", {}, "awful update-odds");
  if (timing === "past") {
    return h("p", { class: "streak-empty muted" }, "No betting odds are stored for this round, so it has no Streak.");
  }
  if (timing === "due") {
    return h(
      "p",
      { class: "streak-stale", role: "status" },
      h("span", { class: "streak-stale-icon", "aria-hidden": "true" }, "⚠"),
      h("span", {}, "No betting odds for this round yet. Run ", command, " on the command line, then reload this page."),
    );
  }
  return h(
    "p",
    { class: "streak-empty muted" },
    "No betting odds for this round yet. Bookmakers usually post them in the week before the round: run ",
    command,
    " then.",
  );
}

// The season's running total as of this round: a big number and what it counts.
function streakTotal(detail) {
  const when = !detail.played
    ? "Current streak"
    : detail.played < detail.total
      ? `So far in ${detail.name}`
      : `After ${detail.name}`;
  const total = detail.streak?.total; // unknown while the reader's weights are being scored
  return h(
    "div",
    { class: `streak-total${total ? " is-running" : ""}` },
    h("span", { class: "streak-count" }, total === undefined ? "…" : String(total)),
    h(
      "span",
      { class: "streak-count-label" },
      h("strong", {}, "right in a row"),
      h("span", { class: "muted" }, when),
    ),
  );
}

function openStreak() {
  if (!state.view) return; // still loading
  showStreak(state.view);
  streakDialog.showModal();
}

// The pop-up's own ‹ and ›: the page behind moves too, and render() redraws the pop-up.
function stepPopUp(name, delta) {
  const [used, other] = delta < 0 ? [`${name}-prev`, `${name}-next`] : [`${name}-next`, `${name}-prev`];
  const focused = document.activeElement === $(used);
  step(delta);
  // At either end the button just used is disabled, so hand its focus to the other one.
  if (focused && $(used).disabled) $(other).focus();
}

function showStreak(detail) {
  $("streak-body").removeAttribute("aria-busy");
  if (!detail.streak) {
    // The reader's weights are in use, and every game's tips are still on their way: the
    // round is drawn again when they arrive.
    allTips().catch(() => {
      const count = streakDialog.querySelector(".streak-count");
      if (count) count.textContent = "–";
    });
  }
  const games = streakGames(detail);
  const short = `$${state.shortPrice.toFixed(2)}`;
  $("streak-label").textContent = `${detail.name}, ${detail.year} · ${plural(games.length, "game")}`;
  streakDialog.classList.toggle("no-odds", !state.odds);
  // With odds databases but no odds for any game this round, there's nothing to go on.
  const missing = state.odds && !detail.games.some((game) => game.odds);
  const stale =
    state.odds && detail.odds_stale && !missing
      ? h(
          "p",
          { class: "streak-stale", role: "status" },
          h("span", { class: "streak-stale-icon", "aria-hidden": "true" }, "⚠"),
          h(
            "span",
            {},
            "The odds for this round may be out of date. Run ",
            h("code", {}, "awful update-odds"),
            " on the command line, then reload this page.",
          ),
        )
      : null;
  $("streak-body").replaceChildren(
    streakTotal(detail),
    ...(stale ? [stale] : []),
    ...(missing && games.length ? [missingOdds(detail.odds_timing)] : []),
    missing && !games.length
      ? missingOdds(detail.odds_timing)
      : games.length
      ? h(
          "ul",
          { class: "streak-list" },
          h(
            "li",
            { class: "streak-row streak-headings", "aria-hidden": "true" },
            h("span", {}, "Game"),
            state.odds ? h("span", {}, "Odds") : null,
            h("span", {}, "Sure"),
            h("span", {}),
          ),
          ...games.map((game) => streakRow(game, isFreeHit(detail, game))),
        )
      : h("p", { class: "streak-empty muted" }, "No game this round is that safe. Maybe sit this one out."),
  );
  const rule = state.odds
    ? `Games awful is at least ${pct(STREAK_SUPPORT)} sure of where the bookmakers' favourite is ${short} or shorter. ` +
      "awful's tip is in bold. Odds are the latest fetched with awful update-odds."
    : "Games awful is 100% sure of: every engine with a say backs the same team. awful's tip is in bold.";
  $("streak-note").textContent =
    `${rule} A wrong tip resets the streak to zero, and the first game to start after its final siren ` +
    "is a free hit, tipped however unsure awful is.";
}

$("streak-open").addEventListener("click", openStreak);
$("streak-close").addEventListener("click", () => streakDialog.close());
$("streak-prev").addEventListener("click", () => stepPopUp("streak", -1));
$("streak-next").addEventListener("click", () => stepPopUp("streak", 1));
streakDialog.addEventListener("click", (event) => {
  if (event.target === streakDialog) streakDialog.close(); // a click on the backdrop
});

// --- Gauntlet (R56) ---------------------------------------------------------------

// One team to win each round, each team once only. awful.gauntlet explains the method;
// planGauntlet() and gauntletRun() do as its plan() and run() do.
const GAUNTLET_REFINEMENTS = 6;
const GAUNTLET_NEVER = 1e-6; // stands in for no chance: a team with no game that round
const gauntletDialog = $("gauntlet-dialog");
const gauntletData = new Map(); // year -> api/gauntlet/{year}
let gauntletRequest = 0; // as ladderRequest

// The column for each row that gives the least total cost, as awful.gauntlet.assign.
function assignColumns(cost) {
  const rows = cost.length;
  const columns = cost[0].length;
  const u = Array(rows + 1).fill(0);
  const v = Array(columns + 1).fill(0);
  const rowOf = Array(columns + 1).fill(0);
  for (let row = 1; row <= rows; row++) {
    rowOf[0] = row;
    let column = 0;
    const least = Array(columns + 1).fill(Infinity);
    const previous = Array(columns + 1).fill(0);
    const seen = Array(columns + 1).fill(false);
    while (rowOf[column]) {
      seen[column] = true;
      const current = rowOf[column];
      let delta = Infinity;
      let following = 0;
      for (let j = 1; j <= columns; j++) {
        if (seen[j]) continue;
        const reduced = cost[current - 1][j - 1] - u[current] - v[j];
        if (reduced < least[j]) {
          least[j] = reduced;
          previous[j] = column;
        }
        if (least[j] < delta) {
          delta = least[j];
          following = j;
        }
      }
      for (let j = 0; j <= columns; j++) {
        if (seen[j]) {
          u[rowOf[j]] += delta;
          v[j] -= delta;
        } else least[j] -= delta;
      }
      column = following;
    }
    while (column) {
      rowOf[column] = rowOf[previous[column]];
      column = previous[column];
    }
  }
  const result = Array(rows).fill(0);
  for (let j = 1; j <= columns; j++) if (rowOf[j]) result[rowOf[j] - 1] = j - 1;
  return result;
}

// Each team's chance of winning in round `index`, as judged when round `asOf` began.
function gauntletChances(season, index, asOf) {
  const ratings = season.rounds[asOf].ratings;
  const chances = new Map();
  for (const game of season.rounds[index].games) {
    const margin = (ratings[game.home] ?? 0) - (ratings[game.away] ?? 0) + game.edge;
    const home = index === asOf && game.chance !== null ? game.chance : 1 / (1 + Math.exp(-season.slope * margin));
    chances.set(game.home, home).set(game.away, 1 - home);
  }
  return chances;
}

function planGauntlet(season, asOf, start, used) {
  const teams = season.teams.map((team) => team.id).filter((id) => !used.has(id));
  const indexes = season.rounds.map((_, i) => i).slice(start, start + teams.length);
  if (!indexes.length) return [];
  const chances = indexes.map((i) => gauntletChances(season, i, asOf));
  const cost = chances.map((p) => teams.map((id) => -Math.log(Math.max(p.get(id) ?? 0, GAUNTLET_NEVER))));
  let weights = cost.map(() => 1);
  let chosen = [];
  for (let n = 0; n < GAUNTLET_REFINEMENTS; n++) {
    chosen = assignColumns(cost.map((row, i) => row.map((c) => weights[i] * c)));
    let alive = 1;
    const survival = cost.map((row, i) => (alive *= Math.exp(-row[chosen[i]])));
    const ahead = survival.map((_, i) => survival.slice(i).reduce((sum, x) => sum + x, 0));
    weights = ahead.map((x) => Math.max(x / ahead[0], 1e-4));
  }
  return indexes.map((index, i) => {
    const team = teams[chosen[i]];
    const plays = chances[i].has(team);
    return { index, team: plays ? team : null, chance: plays ? chances[i].get(team) : 0, planned: index > start };
  });
}

// awful's own Gauntlet as round `view` shows it: a pick for every round, with the result
// of those played by then. It keeps picking after a wrong one.
function gauntletRun(season, view) {
  const now = Math.min(view, season.current);
  let picks = [];
  for (let index = season.start; index <= now; index++) {
    const used = new Set(picks.map((p) => p.team));
    const plan = planGauntlet(season, index, index, used);
    if (index === now) picks.push(...plan);
    else picks.push(plan[0] ?? { index, team: null, chance: 0, planned: false });
  }
  if (now < season.start) {
    picks = planGauntlet(season, now, season.start, new Set()).map((p) => ({ ...p, planned: true }));
  }
  return picks.map((p) => {
    const game = p.index <= view ? gauntletGame(season, p) : null;
    return { ...p, correct: game?.scores ? gauntletMargin(game, p.team) > 0 : null };
  });
}

const gauntletGame = (season, pick) =>
  season.rounds[pick.index].games.find((g) => pick.team !== null && (g.home === pick.team || g.away === pick.team)) ?? null;

const gauntletMargin = (game, team) => (game.scores[0] - game.scores[1]) * (game.home === team ? 1 : -1);

function openGauntlet() {
  if (!state.view) return; // still loading
  $("gauntlet-body").replaceChildren(h("p", { class: "streak-empty muted" }, "Running the gauntlet…"));
  showGauntlet();
  gauntletDialog.showModal();
}

async function showGauntlet() {
  const { year, number } = state;
  const request = ++gauntletRequest;
  $("gauntlet-label").textContent = `${seasonFor(year)?.rounds.find((r) => r.number === number)?.name ?? "Round"}, ${year}`;
  let season = gauntletData.get(year);
  if (!season) {
    try {
      season = await api(`api/gauntlet/${year}`);
      gauntletData.set(year, season);
    } catch (error) {
      if (request !== gauntletRequest) return;
      const retry = h("button", { type: "button", class: "button" }, "Kick it again");
      retry.addEventListener("click", showGauntlet);
      $("gauntlet-body").replaceChildren(h("div", { class: "streak-empty muted", role: "alert" }, h("p", {}, error.message), retry));
      $("gauntlet-body").removeAttribute("aria-busy");
      return;
    }
  }
  if (request !== gauntletRequest) return; // moved on meanwhile
  drawGauntlet(season, number);
}

function drawGauntlet(season, number) {
  const body = $("gauntlet-body");
  body.removeAttribute("aria-busy");
  const view = season.rounds.findIndex((r) => r.number === number);
  if (view < 0) {
    body.replaceChildren(h("p", { class: "streak-empty muted" }, "The Gauntlet is over: it has only home-and-away rounds."));
    return;
  }
  const picks = gauntletRun(season, view);
  const here = picks.find((p) => p.index === view);
  const used = new Set(picks.filter((p) => p.index < view && !p.planned).map((p) => p.team));
  const teams = new Map(season.teams.map((team) => [team.id, team]));
  const note =
    "One team to win each round, each team once only: a draw or a loss knocks you out. Faded picks are planned, and may " +
    `change. Chances come from ${season.odds ? "betting odds for the round itself, and otherwise from " : ""}awful's Scoring Shots ratings.`;
  body.replaceChildren(
    gauntletStatus(season, view, picks, teams),
    ...(here ? [gauntletPick(season, here, teams)] : []),
    gauntletTeams(season, used, here?.team),
    h(
      "section",
      { class: "gauntlet-plan" },
      h("h3", {}, "Round by round"),
      h("ol", {}, ...picks.map((p) => gauntletRow(season, p, p.index === view, teams))),
    ),
    h("p", { class: "gauntlet-note muted" }, note),
  );
}

// How awful's own run stands: a big number of rounds survived, and what happened.
function gauntletStatus(season, view, picks, teams) {
  const starting = Math.min(view, season.current) < season.start;
  const outAt = picks.findIndex((p) => p.correct === false);
  const survived = (outAt < 0 ? picks : picks.slice(0, outAt)).filter((p) => p.correct).length;
  let line = "awful is still in";
  if (starting) line = `Starts in ${season.rounds[season.start].name}`;
  else if (outAt >= 0) {
    const out = picks[outAt];
    const margin = -gauntletMargin(gauntletGame(season, out), out.team);
    const result = margin ? `lost by ${margin}` : "drew";
    line = `Out in ${season.rounds[out.index].name}: ${teams.get(out.team).display} ${result}`;
    if (out.index < view) line += ". Still picking, in case you're in";
  }
  return h(
    "div",
    { class: `streak-total${survived && outAt < 0 ? " is-running" : ""}` },
    h("span", { class: "streak-count" }, String(survived)),
    h(
      "span",
      { class: "streak-count-label" },
      h("strong", {}, `${survived === 1 ? "round" : "rounds"} survived`),
      h("span", { class: `muted${outAt >= 0 ? " is-out" : ""}` }, line),
    ),
  );
}

function gauntletMark(correct) {
  if (correct === null) return h("span", { class: "streak-mark", "aria-hidden": "true" });
  return h(
    "span",
    { class: `streak-mark ${correct ? "is-right" : "is-wrong"}`, role: "img", "aria-label": correct ? "right" : "wrong" },
    correct ? "✓" : "✗",
  );
}

function gauntletPick(season, pick, teams) {
  if (pick.team === null) return h("p", { class: "streak-empty muted" }, "No team that's left plays this round.");
  const game = gauntletGame(season, pick);
  const team = teams.get(pick.team);
  const opponent = teams.get(game.home === pick.team ? game.away : game.home);
  const result = pick.correct === null ? null : gauntletMargin(game, pick.team);
  const outcome = result === null ? null : result ? `${result > 0 ? "Won" : "Lost"} by ${Math.abs(result)}` : "Drew";
  return h(
    "div",
    { class: "gauntlet-pick" },
    badge(team),
    h(
      "div",
      { class: "gauntlet-pick-team" },
      h("span", { class: "gauntlet-eyebrow" }, pick.planned ? "Planned pick" : "This round's pick"),
      h("strong", {}, team.display),
      h("span", { class: "muted" }, `v ${opponent.display} at ${game.venue}`),
    ),
    h(
      "div",
      { class: "gauntlet-chance" },
      h("strong", {}, pct(pick.chance)),
      outcome
        ? h("span", { class: pick.correct ? "is-right" : "is-wrong" }, outcome)
        : h("span", { class: "muted" }, "to win"),
    ),
  );
}

// Every team, with those used faded and this round's pick ringed.
function gauntletTeams(season, used, picked) {
  const chips = season.teams.map((team) => {
    const isUsed = used.has(team.id);
    const about = isUsed ? "used" : team.id === picked ? "this round's pick" : "left";
    return h(
      "li",
      {
        class: `gauntlet-team${isUsed ? " is-used" : ""}${team.id === picked ? " is-picked" : ""}`,
        title: team.display,
      },
      badge(team),
      h("span", { "aria-hidden": "true" }, team.abbrev),
      h("span", { class: "visually-hidden" }, `${team.display}, ${about}`),
    );
  });
  return h("section", { class: "gauntlet-teams" }, h("h3", {}, "Teams used"), h("ul", {}, ...chips));
}

function gauntletRow(season, pick, here, teams) {
  const round = season.rounds[pick.index];
  const classes = `gauntlet-row${here ? " is-here" : ""}${pick.planned && !here ? " is-planned" : ""}`;
  const label = h("span", { class: "gauntlet-round" }, round.name.replace(/^Round /, "R"));
  if (pick.team === null) return h("li", { class: classes }, label, h("span", { class: "muted" }, "No team left plays"));
  const game = gauntletGame(season, pick);
  const opponent = teams.get(game.home === pick.team ? game.away : game.home);
  return h(
    "li",
    { class: classes, "aria-current": here ? "true" : null },
    label,
    badge(teams.get(pick.team)),
    h(
      "span",
      { class: "gauntlet-match" },
      h("strong", {}, teams.get(pick.team).display),
      h("span", { class: "muted" }, ` v ${opponent.abbrev}`),
    ),
    h("span", { class: "streak-sure" }, pct(pick.chance)),
    gauntletMark(pick.correct),
  );
}

$("gauntlet-open").addEventListener("click", openGauntlet);
$("gauntlet-close").addEventListener("click", () => gauntletDialog.close());
$("gauntlet-prev").addEventListener("click", () => stepPopUp("gauntlet", -1));
$("gauntlet-next").addEventListener("click", () => stepPopUp("gauntlet", 1));
gauntletDialog.addEventListener("click", (event) => {
  if (event.target === gauntletDialog) gauntletDialog.close(); // a click on the backdrop
});

let resultsRequest = 0; // as ladderRequest

async function openResults() {
  resultsDialog.showModal();
  const request = ++resultsRequest;
  const { weights } = state;
  const custom = Boolean(weights);
  $("results-label").replaceChildren(RESULTS_LABEL, custom ? weightsChip() : "");
  const note = custom
    ? "Home-and-away games, tipped with your weights. Draws count as correct."
    : RESULTS_NOTE;
  $("results-note").textContent = `${note} ${BEST_NOTE}`;
  if (!resultsData || custom) {
    $("results-body").replaceChildren(h("p", { class: "ladder-loading" }, "Counting the ticks…"));
  }
  try {
    resultsData ??= await api("api/results");
    // With the reader's weights, score every season again in the browser (R47).
    const data = custom ? customResults(await allTips(), weights, resultsData) : resultsData;
    if (request !== resultsRequest) return;
    $("results-body").replaceChildren(
      data.seasons.length
        ? resultsTable(data)
        : h("p", { class: "ladder-loading" }, "No played games to score yet."),
    );
  } catch (error) {
    if (request !== resultsRequest) return;
    $("results-body").replaceChildren(h("p", { class: "ladder-error" }, error.message));
  }
}

// --- theme (Auto follows the device; Light and Dark override it) ---------------
const THEMES = ["auto", "light", "dark"];
const THEME_NAMES = { auto: "Auto", light: "Light", dark: "Dark" };
const deviceDark = window.matchMedia("(prefers-color-scheme: dark)");

function showTheme() {
  const choice = document.documentElement.dataset.themeChoice || "auto";
  const next = THEMES[(THEMES.indexOf(choice) + 1) % THEMES.length];
  const now = choice === "auto" ? ` (${deviceDark.matches ? "dark" : "light"}, like your device)` : "";
  const button = $("theme-toggle");
  button.dataset.tip = `Theme: ${THEME_NAMES[choice]}`;
  button.setAttribute("aria-label", `Theme: ${THEME_NAMES[choice]}${now}. Switch to ${THEME_NAMES[next]}`);
}

function setTheme(choice) {
  const root = document.documentElement;
  root.dataset.themeChoice = choice;
  if (choice === "auto") delete root.dataset.theme;
  else root.dataset.theme = choice;
  try {
    if (choice === "auto") localStorage.removeItem("awful-theme");
    else localStorage.setItem("awful-theme", choice);
  } catch {
    // private browsing: the choice lasts for this page only
  }
  showTheme();
}

$("theme-toggle").addEventListener("click", () => {
  const choice = document.documentElement.dataset.themeChoice || "auto";
  setTheme(THEMES[(THEMES.indexOf(choice) + 1) % THEMES.length]);
});
deviceDark.addEventListener("change", showTheme);
showTheme();

$("results-open").addEventListener("click", openResults);
$("results-close").addEventListener("click", () => resultsDialog.close());
resultsDialog.addEventListener("click", (event) => {
  if (event.target === resultsDialog) resultsDialog.close(); // a click on the backdrop
});

// --- Team Results (R51): one team's season, round by round -----------------------

const teamResultsDialog = $("team-results-dialog");
const TEAM_KEY = "awful-team";
const teamResultsData = new Map(); // year -> api/teams/{year}, or the promise of it
const teamPick = { year: null, team: null };

function teamSeason(year) {
  if (!teamResultsData.has(year)) {
    const loading = api(`api/teams/${year}`).catch((error) => {
      teamResultsData.delete(year);
      throw error;
    });
    teamResultsData.set(year, loading);
  }
  return teamResultsData.get(year);
}

function rememberedTeam() {
  try {
    return Number(localStorage.getItem(TEAM_KEY)) || null;
  } catch {
    return null;
  }
}

async function openTeamResults() {
  if (!state.seasons.length) return;
  teamPick.year = state.year ?? state.seasons.at(-1).year; // the season being shown
  teamPick.team ??= rememberedTeam();
  $("team-results-year").replaceChildren(
    ...[...state.seasons].reverse().map((s) => h("option", { value: s.year, selected: s.year === teamPick.year }, s.year)),
  );
  teamResultsDialog.showModal();
  await showTeamResults();
}

// With the reader's weights, tip unplayed games and predict the ladder in the browser.
async function teamRows(data, teamId, weights) {
  const rows = data.rows[String(teamId)] ?? [];
  if (!weights) return rows;
  const tips = await allTips();
  const games = new Map((tips.byYear.get(data.year) ?? []).map((g) => [g.id, g]));
  const ladders = new Map();
  const positionAfter = (number) => {
    if (!ladders.has(number)) {
      const table = customLadder(tips, weights, data.year, number);
      ladders.set(number, new Map(table.rows.map((r) => [r.team.id, r.position])));
    }
    return ladders.get(number).get(teamId) ?? null;
  };
  return rows.map((row) => {
    let { game } = row;
    if (game && games.has(game.id)) {
      const tip = combine(games.get(game.id), weights);
      const winner = tip && (tip.winner.id === game.home?.id ? game.home : game.away);
      game = { ...game, consensus: tip && { winner, margin: tip.margin, correct: tip.correct } };
    }
    return { ...row, game, position: row.predicted ? positionAfter(row.number) : row.position };
  });
}

let teamResultsRequest = 0; // as ladderRequest

async function showTeamResults() {
  const year = teamPick.year;
  const request = ++teamResultsRequest;
  const body = $("team-results-body");
  const { weights } = state;
  const custom = Boolean(weights);
  $("team-results-label").replaceChildren(
    "Each round's game, awful's tip and the ladder after it",
    custom ? weightsChip() : "",
  );
  const clearSummary = () => { // the last season's, which isn't this one's
    $("team-results-stat").hidden = true;
    $("team-results-note").textContent = "";
  };
  if (!(teamResultsData.get(year)?.rows)) {
    clearSummary();
    body.replaceChildren(h("p", { class: "ladder-loading" }, "Turning back the fixture…"));
  }
  try {
    const data = await teamSeason(year);
    teamResultsData.set(year, data);
    if (request !== teamResultsRequest) return;
    if (!data.teams.some((t) => t.id === teamPick.team)) teamPick.team = data.teams[0]?.id ?? null;
    $("team-results-team").replaceChildren(
      ...data.teams.map((t) => h("option", { value: t.id, selected: t.id === teamPick.team }, t.display)),
    );
    if (teamPick.team === null) {
      $("team-results-stat").hidden = true;
      body.replaceChildren(h("p", { class: "ladder-loading" }, "No games stored for this season."));
      return;
    }
    const team = data.teams.find((t) => t.id === teamPick.team);
    const rows = await teamRows(data, team.id, weights);
    if (request !== teamResultsRequest) return;
    body.replaceChildren(teamResultsTable(team, rows));
    showTeamTipping(team, rows);
    const predicted = rows.some((r) => r.predicted);
    $("team-results-note").textContent = [
      "Home-and-away rounds.",
      custom ? "Tips use your weights." : "Tips are awful's consensus at the time.",
      predicted ? `Ladder positions in italics are predicted: games still to play count as ${custom ? "your weights tip" : "awful tips"} them.` : "",
    ].filter(Boolean).join(" ");
  } catch (error) {
    if (request !== teamResultsRequest) return;
    clearSummary();
    body.replaceChildren(h("p", { class: "ladder-error" }, error.message));
  }
}

// How often awful tipped this team's played games right, e.g. "76% · 17 of 22".
function showTeamTipping(team, rows) {
  const stat = $("team-results-stat");
  const tipped = rows.filter((r) => r.game?.consensus && r.game.consensus.correct !== null);
  if (!tipped.length) {
    stat.hidden = true;
    return;
  }
  const correct = tipped.filter((r) => r.game.consensus.correct).length;
  const share = Math.round((100 * correct) / tipped.length);
  stat.replaceChildren(
    h("strong", {}, `${share}%`),
    h("span", {}, `awful tipped ${team.display} correctly`, h("span", { class: "muted" }, `${correct} of ${plural(tipped.length, "game")}`)),
  );
  stat.hidden = false;
}

function teamResultsTable(team, rows) {
  const teamCell = (side) =>
    h(
      "td",
      { class: `tr-team${side.id === team.id ? " is-picked" : ""}` },
      h(
        "span",
        { class: "team-cell" },
        badge(side),
        h("span", { class: "team-name-full" }, side.display),
        h("span", { class: "team-name-short" }, side.abbrev),
      ),
    );
  const scoreCell = (game) => {
    if (!game.score) return h("td", { class: "tr-score muted" }, "–");
    const s = game.score;
    // goals.behinds (points); just the points on a phone.
    const side = (goals, behinds, points) =>
      h(
        "span",
        { class: "tr-score-side" },
        h("span", { class: "tr-long" }, ...scoreParts(goals, behinds, points)),
        h("span", { class: "tr-short" }, String(points)),
      );
    return h(
      "td",
      { class: `tr-score${game.status === "live" ? " is-live" : ""}` },
      side(s.home_goals, s.home_behinds, s.home),
      h("span", { class: "tr-dash", "aria-hidden": "true" }, "–"),
      side(s.away_goals, s.away_behinds, s.away),
    );
  };
  const tipCell = (game) => {
    const tip = game.consensus;
    if (!tip) return h("td", { class: "tr-tip muted" }, "–");
    const by = tip.margin === null ? "" : ` by ${Math.round(tip.margin)}`;
    const mark =
      tip.correct === null
        ? null
        : h("span", { class: `tr-mark ${tip.correct ? "is-right" : "is-wrong"}`, "aria-label": tip.correct ? "correct" : "wrong" }, tip.correct ? "✓" : "✗");
    return h(
      "td",
      { class: "tr-tip" },
      h("span", { class: "tr-tip-inner" }, badge(tip.winner), h("span", {}, tip.winner.abbrev, h("span", { class: "tr-by" }, by)), mark),
    );
  };
  const resultCell = (game) => {
    if (game.status === "upcoming") return h("td", { class: "tr-result muted" }, "–");
    if (game.status === "live") return h("td", { class: "tr-result" }, h("span", { class: "tr-pill is-live" }, "Live"));
    const ours = game.home.id === team.id ? game.score.home : game.score.away;
    const theirs = game.home.id === team.id ? game.score.away : game.score.home;
    const [label, short, cls] = ours > theirs ? ["Won", "W", "is-won"] : ours < theirs ? ["Lost", "L", "is-lost"] : ["Drew", "D", "is-drew"];
    const by = ours === theirs ? "" : ` by ${Math.abs(ours - theirs)}`;
    return h(
      "td",
      { class: "tr-result" },
      h("span", { class: `tr-pill ${cls}`, title: `${label}${by}` }, h("span", { class: "tr-long" }, `${label}${by}`), h("span", { class: "tr-short" }, short)),
    );
  };
  let previous = null;
  const positionCell = (row) => {
    const at = row.position;
    const move = previous !== null && at !== null && at !== previous ? (at < previous ? "up" : "down") : null;
    const moved = move ? Math.abs(at - previous) : 0;
    previous = at ?? previous;
    return h(
      "td",
      { class: `tr-pos${row.predicted ? " is-predicted" : ""}`, title: row.predicted ? "Predicted" : null },
      at === null ? "–" : ordinal(at),
      // Always there, so the positions line up whether or not the team moved.
      h("span", move ? { class: `tr-move is-${move}`, "aria-label": `${move} ${moved}` } : { class: "tr-move", "aria-hidden": "true" }, move === "up" ? "▲" : move ? "▼" : ""),
    );
  };
  // "Round 7" is 7; the Opening Round is OR.
  const roundLabel = (row) => (row.name === "Opening Round" ? "OR" : row.name.replace(/^Round /, ""));
  // [heading, shorter heading for a phone]
  const labels = [["Rd"], ["Home"], ["Away"], ["Score"], ["Tip"], ["Result", "W/L"], ["Ladder", "Pos"]];
  const heading = ([long, short]) =>
    h(
      "th",
      { scope: "col", "aria-label": long },
      short ? [h("span", { class: "tr-long" }, long), h("span", { class: "tr-short" }, short)] : long,
    );
  return h(
    "table",
    { class: "ladder-table team-results-table" },
    h("thead", {}, h("tr", {}, ...labels.map(heading))),
    h(
      "tbody",
      {},
      ...rows.map((row) =>
        row.game
          ? h(
              "tr",
              { class: row.game.status === "upcoming" ? "is-upcoming" : "" },
              h("td", { class: "tr-round", title: row.name }, roundLabel(row)),
              teamCell(row.game.home),
              teamCell(row.game.away),
              scoreCell(row.game),
              tipCell(row.game),
              resultCell(row.game),
              positionCell(row),
            )
          : h(
              "tr",
              { class: "is-bye" },
              h("td", { class: "tr-round", title: row.name }, roundLabel(row)),
              h("td", { class: "tr-bye", colspan: "5" }, "Bye"),
              positionCell(row),
            ),
      ),
    ),
  );
}

$("team-results-open").addEventListener("click", openTeamResults);
$("team-results-close").addEventListener("click", () => teamResultsDialog.close());
teamResultsDialog.addEventListener("click", (event) => {
  if (event.target === teamResultsDialog) teamResultsDialog.close(); // a click on the backdrop
});
$("team-results-year").addEventListener("change", (event) => {
  teamPick.year = Number(event.target.value);
  showTeamResults();
});
$("team-results-team").addEventListener("change", (event) => {
  teamPick.team = Number(event.target.value);
  try {
    localStorage.setItem(TEAM_KEY, String(teamPick.team));
  } catch {
    // private browsing: the choice lasts for this page only
  }
  showTeamResults();
});

// --- the menu (R48): Ladder, Team Results, Tipping Results and Consensus ------------------------

const menu = $("site-menu");
const menuButton = $("menu-open");
const menuItems = () => [...menu.querySelectorAll(".menu-item:not(:disabled)")];

function setMenu(open) {
  menu.hidden = !open;
  menuButton.setAttribute("aria-expanded", String(open));
  if (open) menuItems()[0]?.focus();
}

menuButton.addEventListener("click", () => setMenu(menu.hidden));
// Choosing an item closes the menu; the item's own handler opens its pop-up. This runs
// first (it captures the click), so the pop-up opens with the menu button focused and
// gives it back the focus on closing: the item itself is hidden by then.
menu.addEventListener("click", (event) => {
  if (!event.target.closest(".menu-item")) return;
  setMenu(false);
  menuButton.focus();
}, true);
document.addEventListener("click", (event) => {
  if (!menu.hidden && !menu.contains(event.target) && !menuButton.contains(event.target)) setMenu(false);
});
menu.addEventListener("keydown", (event) => {
  const items = menuItems();
  const at = items.indexOf(document.activeElement);
  const go = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1 }[event.key];
  if (go !== undefined) {
    event.preventDefault();
    items[(go + items.length) % items.length]?.focus();
  } else if (event.key === "Tab") {
    setMenu(false);
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || menu.hidden) return;
  setMenu(false);
  menuButton.focus();
});

// --- the Konami code: up up down down left right left right B A ---------------

const KONAMI = ["arrowup", "arrowup", "arrowdown", "arrowdown", "arrowleft", "arrowright", "arrowleft", "arrowright", "b", "a"];
const crowsDialog = $("crows-dialog");
let konamiAt = 0; // how much of the code has been typed
let konamiRound = null; // the round showing when it began: its arrows change rounds too

document.addEventListener("keydown", (event) => {
  // Arrow keys in a field change it (the season and round lists): leave those alone.
  if (event.target.closest?.("input, select, textarea") || document.querySelector("dialog[open]") || !menu.hidden) return;
  const key = event.key.toLowerCase();
  konamiAt = key === KONAMI[konamiAt] ? konamiAt + 1 : key === KONAMI[0] ? 1 : 0;
  if (konamiAt === 1) konamiRound = { year: state.year, number: state.number };
  if (konamiAt < KONAMI.length) return;
  konamiAt = 0;
  const { year, number } = konamiRound;
  if (number !== null && (state.year !== year || state.number !== number)) go(year, number);
  $("crows-crow").src ||= `${BASE}static/crow.jpg`; // fetched the first time only
  crowsDialog.showModal();
  startStreamers();
  raiseFlags();
});
crowsDialog.addEventListener("close", stopStreamers);

// Crows-coloured streamers flow from the top of the screen to the bottom, over and over,
// for as long as the crow is out.
const STREAMER_COLOURS = ["#e21937", "#002b5c", "#ffd200"]; // red, blue and gold
const streamers = $("streamers");

function startStreamers() {
  if (!streamers.showPopover || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const count = Math.round(Math.min(48, Math.max(20, window.innerWidth / 28)));
  const ribbons = Array.from({ length: count }, (_, i) => {
    const ribbon = h("span", {
      class: "streamer",
      style: {
        "--x": `${((i + Math.random()) / count) * 100}%`,
        "--w": `${8 + Math.random() * 8}px`,
        "--t": `${3.2 + Math.random() * 2.6}s`, // to fall the height of the screen
        "--d": `${Math.random() * 3}s`, // a staggered start, all from the top
        "--s": `${0.5 + Math.random() * 0.6}s`, // to twist one way and back
        "--r": `${-25 + Math.random() * 50}deg`,
        color: STREAMER_COLOURS[i % STREAMER_COLOURS.length],
      },
    });
    // A curly ribbon, drawn in the streamer's colour (no user data in this markup).
    ribbon.innerHTML =
      '<svg viewBox="0 0 12 120" preserveAspectRatio="none"><path d="M6 0 C 12 10, 12 20, 6 30 S 0 50, 6 60 S 12 80, 6 90 S 0 110, 6 120" /></svg>';
    return ribbon;
  });
  streamers.replaceChildren(...ribbons);
  if (!streamers.matches(":popover-open")) streamers.showPopover(); // shown after the dialog, so above it
}

function stopStreamers() {
  if (streamers.hidePopover && streamers.matches(":popover-open")) streamers.hidePopover();
  streamers.replaceChildren();
}
crowsDialog.addEventListener("click", (event) => {
  if (event.target === crowsDialog) crowsDialog.close(); // a click on the backdrop
});

// The code also raises a Crows flag on each of the scoreboard's poles. They fly from then
// on, whichever round is showing, until the page is reloaded.
// One band of each colour, from the top. The blue is a little lighter than the
// streamers', to show on the dark theme.
const FLAG_BANDS = ["#e21937", "#14448a", "#ffd200"];
const calm = matchMedia("(prefers-reduced-motion: reduce)");
let flags = []; // each pole's canvas, and how its cloth moves
let flagsInView = false;
let flagsFrame = 0; // the next animation frame, or 0 while the flags are still

function raiseFlags() {
  if (flags.length) return; // already flying
  const board = $("round-score");
  board.classList.add("has-flags");
  flags = [...board.querySelectorAll(".sb-posts b")].map((pole, i) => {
    const canvas = h("canvas", { class: "sb-cloth" });
    pole.append(h("span", { class: "sb-flag", style: { "--i": i } }, canvas));
    // Each flag has its own rhythm, so that no two move together for long.
    return { canvas, phase: i * 2.4, speed: 0.85 + ((i * 5) % 6) * 0.055 };
  });
  drawFlags(performance.now());
  const resized = new ResizeObserver(() => drawFlags(performance.now()));
  for (const { canvas } of flags) resized.observe(canvas);
  new IntersectionObserver((entries) => {
    flagsInView = entries.at(-1).isIntersecting;
    waveFlags();
  }).observe(board.querySelector(".sb-posts"));
  calm.addEventListener("change", waveFlags);
}

// Wave while there's someone to see it: not off screen, nor with reduced motion.
function waveFlags() {
  cancelAnimationFrame(flagsFrame);
  flagsFrame = 0;
  if (!flagsInView || calm.matches) return;
  const step = (now) => {
    drawFlags(now);
    flagsFrame = requestAnimationFrame(step);
  };
  flagsFrame = requestAnimationFrame(step);
}

function drawFlags(now) {
  const time = calm.matches ? 0 : now / 1000;
  for (const flag of flags) drawFlag(flag, time);
}

// The cloth, a column of pixels at a time: held at the pole on its left, with waves that
// grow as they run to its free end, lit on one side of each fold and shaded on the other.
function drawFlag({ canvas, phase, speed }, time) {
  const scale = window.devicePixelRatio || 1;
  const width = Math.round(canvas.clientWidth * scale);
  const height = Math.round(canvas.clientHeight * scale);
  if (!width || !height) return; // its pole isn't showing
  if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, { width, height });
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, width, height);
  const t = time * speed;
  const gust = 1 + 0.25 * Math.sin(t * 0.9 + phase);
  const length = Math.round(width * (0.95 + 0.05 * Math.sin(t * 1.3 + phase)));
  const drop = width * 0.6; // the height of the cloth
  const top = (height - drop) / 2;
  for (let x = 0; x < length; x++) {
    const u = x / length;
    const angle = 7.4 * u - 6.2 * t - phase;
    const ripple = 12.5 * u - 9.1 * t - phase * 1.7;
    const lift = width * gust * u ** 0.75 * (0.085 * Math.sin(angle) + 0.022 * Math.sin(ripple));
    const y = top + lift + width * 0.05 * u * u; // sagging a little at the free end
    FLAG_BANDS.forEach((colour, i) => {
      const above = (drop * i) / FLAG_BANDS.length;
      ctx.fillStyle = colour;
      ctx.fillRect(x, y + above, 1, drop - above); // down to the hem, so no gaps show between bands
    });
    const light = Math.min(1, u * 4) * (0.8 * Math.cos(angle) + 0.2 * Math.cos(ripple));
    ctx.fillStyle = light > 0 ? `rgb(255 255 255 / ${light * 0.26})` : `rgb(0 0 0 / ${-light * 0.3})`;
    ctx.fillRect(x, y, 1, drop);
  }
}

$("ladder-open").addEventListener("click", openLadder);
$("ladder-close").addEventListener("click", () => ladderDialog.close());
ladderDialog.addEventListener("click", (event) => {
  // Only a click on the backdrop closes it: the resize corner belongs to the dialog too.
  const box = ladderDialog.getBoundingClientRect();
  const inside = event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
  if (event.target === ladderDialog && !inside) ladderDialog.close();
});

function render(source) {
  const detail = state.weights ? withWeights(source, state.weights) : source;
  state.view = detail; // the round as shown, with the reader's weights
  stopLoading();
  $("ladder-open").disabled = false;
  $("alert").hidden = true;
  renderRoundScore(detail);
  renderRoundHead(detail);
  renderGames(detail.games);
  renderResting(detail);
  renderTally(detail.tally);
  if (streakDialog.open) showStreak(detail);
  if (gauntletDialog.open) showGauntlet();
  celebrate(detail);
}

// --- navigation --------------------------------------------------------------

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// `hold`: keep the loader up until it has shown for at least this many milliseconds.
async function go(year, number, { replace = false, hold = 0 } = {}) {
  state.year = year;
  state.number = number;
  state.detail = null; // so nothing redraws the old round while this one loads, or if it fails
  state.view = null;
  fillControls();
  setUrl(year, number, { replace });
  showLoading();
  countView();
  for (const name of ["streak", "gauntlet"]) {
    if ($(`${name}-dialog`).open) $(`${name}-body`).setAttribute("aria-busy", "true"); // until render()
  }
  try {
    const detail = await api(`api/rounds/${year}/${number}`);
    if (dataChanged) await refreshData();
    await sleep(hold - (performance.now() - loadingSince));
    if (state.year !== year || state.number !== number) return; // moved on meanwhile
    state.detail = detail;
    state.explanations = detail.explanations; // the same for every round
    render(state.detail);
  } catch (error) {
    if (state.year !== year || state.number !== number) return; // moved on meanwhile
    showAlert(error.message, () => go(year, number, { replace: true }));
    streakDialog.close(); // the page behind says what went wrong, and offers to try again
    gauntletDialog.close();
  }
  fillControls();
}

function defaultRoute() {
  if (state.seasons.length === 0) return null;
  const opening = state.defaultRound;
  if (opening) return opening;
  const latest = state.seasons[state.seasons.length - 1];
  return { year: latest.year, number: openingRound(latest.year) ?? 1 };
}

async function loadSeasons() {
  const body = await api("api/seasons");
  state.seasons = body.seasons;
  $("team-results-open").disabled = !state.seasons.length;
  state.defaultRound = body.default ? { year: body.default.year, number: body.default.number } : null;
  state.saved = body.weights ?? null;
  state.rules = body.consensus ?? null;
  state.odds = Boolean(body.odds);
  state.shortPrice = body.short_price ?? SHORT_PRICE;
  state.weights = loadWeights();
  showWeightsButton();
}

// After awful update (or new odds or weights) with the page open: forget everything kept
// from the old data, so the pop-ups and drop-downs agree with the round.
async function refreshData() {
  resultsData = null;
  tipsData = null;
  tipsLoading = null;
  teamResultsData.clear();
  gauntletData.clear();
  await loadSeasons();
  dataChanged = false; // last, so a failure tries again
}

async function start() {
  showLoading();
  try {
    await loadSeasons();
    if (STATIC) {
      const build = await api("api/build").catch(() => null); // only a nicety
      state.built = build?.built ? new Date(build.built) : null;
      // The "Tips and scores as of …" note is hidden for now: the site is rebuilt from the
      // committed database, so the build time isn't when the data was updated. The build
      // time is still loaded for the "Score at …" chip on games in play.
      // showBuildNote();
    }
  } catch (error) {
    showAlert(error.message, start);
    return;
  }
  if (state.seasons.length === 0) {
    showAlert(
      STATIC
        ? "There are no rounds on this site yet. Check back soon."
        : "There's no data to show yet. Run awful update, or ./setup.sh, then reload.",
      null,
    );
    return;
  }
  const route = routeFromPath();
  if (STATIC && pagePath() !== BASE && !hasRound(route)) {
    showNotFound(); // GitHub Pages sends 404.html for any address it doesn't have
    return;
  }
  const target = route && seasonFor(route.year) ? route : defaultRoute();
  await go(target.year, target.number, { replace: true, hold: FIRST_LOAD_MS });
}

// The round a season opens on (R31): this season's current round; a past season's last
// round, where its story ends; otherwise (a season still to come) its first. With no
// current round, between seasons, every stored season is a past one.
function openingRound(year) {
  const rounds = seasonFor(year)?.rounds ?? [];
  const current = state.defaultRound;
  if (current && year === current.year) return current.number;
  if (!current || year < current.year) return rounds.at(-1)?.number;
  return rounds[0]?.number;
}

$("year").addEventListener("change", (event) => {
  const year = Number(event.target.value);
  const number = openingRound(year);
  if (number !== undefined) go(year, number);
});
$("round").addEventListener("change", (event) => go(state.year, Number(event.target.value)));
$("prev").addEventListener("click", () => step(-1));
$("next").addEventListener("click", () => step(1));
$("games").addEventListener("toggle", keepOneEngineSectionOpen, true);
// Keep the popover beside its engine as the page moves.
const followEngine = () => activeRow && placePopover(activeRow);
window.addEventListener("scroll", followEngine, { passive: true });
window.addEventListener("resize", followEngine);

document.addEventListener("keydown", (event) => {
  if (event.target.closest?.("select, input, textarea") || event.metaKey || event.ctrlKey || event.altKey) return;
  // Streak and Gauntlet step through the rounds too.
  const popUp = ["streak", "gauntlet"].find((name) => $(`${name}-dialog`).open);
  const move = popUp ? (delta) => stepPopUp(popUp, delta) : step;
  if (!menu.hidden || (!popUp && document.querySelector("dialog[open]"))) return; // the arrows are theirs
  if (event.key === "ArrowLeft") move(-1);
  if (event.key === "ArrowRight") move(1);
});

window.addEventListener("popstate", () => {
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close(); // it's about the round being left
  const route = routeFromPath();
  if (STATIC && !hasRound(route) && pagePath() !== BASE) showNotFound();
  else if (route && seasonFor(route.year)) go(route.year, route.number, { replace: true });
});

start();
