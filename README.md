# awful

A small app for predicting Australian Football League (AFL) game results.

awful pulls men's AFL fixture and results data from the [Squiggle API](https://api.squiggle.com.au/), stores it in a local SQLite database, and runs pluggable prediction engines to tip the winner of each game in the current round.

> **Status:** early development. The CLI is being built first; a web app is planned for later.

## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)

## Getting started

```sh
git clone https://github.com/mrda/awful.git
cd awful
uv sync
uv run awful
```

## Documentation

- [SPEC.md](SPEC.md) — what awful does: requirements, scope and future work.
- [PLAN.md](PLAN.md) — how the CLI is being built.
- [PROMPTS.md](PROMPTS.md) — the prompts used to develop the project.
