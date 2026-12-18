# Contributing to awful

Thanks for your interest in awful, an Australian Football League (AFL) tipping app.
Bug reports, ideas and code are all welcome. This guide explains how to get them in.

## Reporting issues

Report bugs and request features in GitHub issues:
<https://github.com/mrda/awful/issues>.

Before opening an issue, please search the existing ones to see if it has already been
reported. A good bug report includes:

- what you did, ideally the exact `awful` command or the page and round you were viewing;
- what you expected to happen, and what happened instead;
- the output of `awful --version`, your operating system and Python version;
- any error messages or screenshots.

**Security problems:** please don't open a public issue. Report them privately through
the repository's [security advisories](https://github.com/mrda/awful/security/advisories/new)
instead.

## Pull requests

All changes come in as pull requests on GitHub, and **every pull request must reference
the issue it resolves**. If there isn't an issue yet, open one first, so the change can be
discussed before you put time into it.

Put a closing keyword in the pull request description, for example:

```
Fixes #42
```

GitHub then links the two and closes the issue when the pull request is merged.

When you open a pull request:

1. Fork the repository and create a new branch from `main`.
2. Keep the pull request focused on one issue. Unrelated fixes belong in their own pull
   requests.
3. Add or update tests for the change, and make sure the whole suite passes.
4. Update the documentation (`README.md`, `SPEC.md`) when behaviour changes.
5. Write clear commit messages: a short summary line in the imperative ("Add the Best Team
   column"), a blank line, then the why if it isn't obvious.

A maintainer will review the pull request and may ask for changes before merging it.

## Development setup

awful is a Python project managed with [uv](https://docs.astral.sh/uv/). Source lives in
`src/awful/`.

```sh
git clone https://github.com/<you>/awful.git
cd awful
uv sync                  # create .venv and install dependencies
uv run awful --help      # run the CLI
uv run pytest            # run the tests
uv run ruff check        # lint
uv run ruff format       # format
```

Please work inside the project's virtual environment. Add dependencies with `uv add <pkg>`
(or `uv add --dev <pkg>` for development-only tools), never into the system Python.

Tests use saved responses and must never touch the network.

## Coding standards

- Follow the existing style. `uv run ruff check` and `uv run ruff format` must pass.
- Every new Python file starts with the licence header:

  ```python
  # SPDX-License-Identifier: GPL-2.0-or-later
  # Copyright (C) <year> <your name>
  ```

- User-facing surfaces should look polished. Check spacing, colour, and the empty,
  loading and error states, at both desktop and mobile sizes.

## Licensing of contributions

awful is free software, licensed under the
[GNU General Public License, version 2 or (at your option) any later version](LICENSE)
(`GPL-2.0-or-later`).

By submitting a contribution, you agree that it is licensed under those same terms, and
that you have the right to submit it under them.

### Developer Certificate of Origin

To certify this, sign off each commit with the
[Developer Certificate of Origin](https://developercertificate.org/) (DCO), by adding a
`Signed-off-by` line with your real name and email address:

```
Signed-off-by: Jane Citizen <jane@example.com>
```

`git commit -s` adds the line for you. Pull requests with commits that aren't signed off
can't be merged.

Don't include code you didn't write unless its licence is compatible with
GPL-2.0-or-later, and say where it came from in the pull request.

## Questions

If something here is unclear, or you're not sure whether an idea fits the project, open an
issue and ask.
