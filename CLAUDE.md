# awful

An Australian Football League (AFL) tipping app.

## Development

- Python project managed with [uv](https://docs.astral.sh/uv/); source lives in `src/awful/`.
- Add dependencies with `uv add <pkg>` (or `uv add --dev <pkg>`); run code with `uv run ...`.
- Run tests with `uv run pytest`; lint and format with `uv run ruff check` and `uv run ruff format`.
- Git is used for version control.

## Guidelines

1. **Everything looks premium.** Every user-facing surface should feel polished and high-end, not like a default template: consistent spacing and type, a considered colour palette, smooth transitions, and careful empty, loading and error states. Check the result visually (e.g. screenshots at desktop and mobile sizes) rather than assuming it looks right.

2. **Shorter messages.** Keep replies to the user brief: lead with the outcome, skip the play-by-play, and only include detail they need to act on.

3. **Never send anything without asking.** Get explicit approval each time before anything leaves this machine, e.g. `git push`, creating repos or PRs, publishing, or posting to any external service. Approval for one send doesn't cover the next.

4. **Log prompts in PROMPTS.md.** Append each user prompt, verbatim (typos included), as the next numbered entry in `PROMPTS.md`. Skip simple yes/no answers to questions; record any answer that adds direction or detail.

5. **Work only in the virtualenv.** All development happens in the project's `.venv`. Install dependencies only into the venv (via `uv add` / `uv sync`, or `uv pip` targeting `.venv`). Never install into the system Python or user site-packages, e.g. no `sudo pip`, `pip install --user` or global `uv tool`/`pipx` installs for project needs.

6. **License headers.** awful is GPL-2.0-or-later. Every new Python file starts with:
   ```python
   # SPDX-License-Identifier: GPL-2.0-or-later
   # Copyright (C) 2026 Michael Davies
   ```
