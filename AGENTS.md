# AGENTS.md

Guidance for AI coding assistants working on this repository. Human contributors: see https://portabase.io/docs/cli/contributing.

## Portabase ecosystem

Portabase is an open-source, self-hosted backup and restore platform for databases (PostgreSQL, MySQL/MariaDB, MSSQL, MongoDB, Redis/Valkey, SQLite, Firebird, IBM Db2, Supabase), files and Docker volumes.

| Repository | Role |
|---|---|
| [Portabase/portabase](https://github.com/Portabase/portabase) | Dashboard (Next.js): control plane, UI, API v1, MCP server, schedules, policies, storages, notifications, audit log |
| [Portabase/agent](https://github.com/Portabase/agent) | Agent (Rust): runs next to the data, reports to the dashboard on a short interval, runs backups and restores, writes to the storages |
| [Portabase/cli](https://github.com/Portabase/cli) | CLI (Python): installs and operates dashboard and agent stacks |
| [Portabase/e2e-tests](https://github.com/Portabase/e2e-tests) | End-to-end tests (Playwright) of the dashboard and the agent together |
| [Portabase/unraid-templates](https://github.com/Portabase/unraid-templates) | Unraid Community Apps templates |
| Documentation site ([portabase.io](https://portabase.io/docs)) | User and contributor documentation, English and French |

The documentation at https://portabase.io/docs is the public contract: configuration, environment variables, supported sources, minimum versions. Read it before changing user-visible behaviour and update it (EN + FR) with the change. The documentation source is not public: if you cannot reach it, describe the page change in the pull request under "Cross-repo impact".

### Versions

- The dashboard and the agent are released separately. A dashboard feature that needs a newer agent is gated by a minimum agent version (`src/features/agents/utils/version.ts` in the dashboard), in the form and on the server. The documentation states "Agent X.Y.Z / Dashboard X.Y.Z".
- Versions are computed by release-it from Conventional Commits: `feat` → minor, `fix` → patch, `!` or `BREAKING CHANGE` → major. Mark a commit as breaking only when it is.
- Fields added to the dashboard ↔ agent exchange are optional on the receiving side, so an older peer keeps working.

### Cross-repository changes

Before coding, list the repositories the change touches:

- dashboard ↔ agent contract (status payload, configuration pushed to the agent, new option): both repositories, plus a minimum-version gate in the dashboard;
- new source type or source option: agent, dashboard, CLI (prompts and templates), documentation, e2e-tests;
- any user-visible behaviour: documentation.

If the other repository is available in your workspace, make the matching change there, on its own branch from its base. Otherwise do not guess its code: tell the user what each repository needs and write it in the pull request under "Cross-repo impact".

### Workflow

- Branch from the repository's base branch and open the pull request against it: `dev` for the dashboard and the agent, `main` for the CLI and e2e-tests (the documentation site states its own in its AGENTS.md). For the dashboard and the agent, `dev` → `main` is the maintainers' release pull request.
- Commits follow Conventional Commits on one line: `type(scope): summary` (`feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `ci`, `chore`).
- Pull request title: Conventional Commit form, one clear sentence that says what changes, for example `fix(database): refuse Db2 and Supabase sources on agents older than 1.29.0`. No vague titles ("fix bug", "update", "WIP") and no issue number as the title.
- Pull request description: fill the repository's pull request template when it has one. Open with what changes and why in plain words, then the changes, before / after, risk, how it was checked and the cross-repo impact. Write it for a reviewer who has not seen the work.
- AI disclosure is mandatory: when an AI assistant wrote or changed any part of the pull request (code, tests, documentation, description), say so under "AI assistance" with the tool, the model and what it did. A human reviews the change and owns it. Commits carry no AI co-author trailer unless the maintainers ask for one.

### Standards

- Understand the flow end to end before changing it: read the code you touch and its callers.
- Reuse what exists (helpers, components, patterns) before writing new code. No new dependency for what a few lines can do.
- Make the smallest change that fixes the root cause, in the shared place every caller goes through.
- Before fixing a report, decide whether it is a bug in Portabase or a configuration issue on the user's side. Fix the first; for the second, improve the error message or the documentation.
- Let names explain the code: descriptive variable names, no explanatory comments in new code. The reasoning goes in the pull request.
- Sources are configured two ways: the agent's `databases.json` / `databases.toml` and the dashboard UI. Test a source change through both.
- Never log secrets or credentials, keep them encrypted at rest, and keep authorization checks on the server.
- Touch only what the change needs: no unrelated reformatting, no stray files in commits.

## This repository: CLI

Stack: Python 3.12+, uv, typer, rich (only behind the `ui/` facade), Jinja2 templates for the Docker Compose files; released as a PyInstaller binary (`portabase.spec`). Versions are CalVer `YY.MM.N` in `pyproject.toml`. Pull requests target `main`.

### Commands

- Setup: https://portabase.io/docs/cli/contributing. `uv sync`, then `uv run main.py --help`.
- Checks run by CI, all must pass: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
- `portabase update` only works with the released binary; from source, update with `git pull`.

### Layout

- `commands/`: typer commands (`agent`, `dashboard`, `db`, `config`, …) and interactive flows.
- `engines/`: one module per source type, subclassing `DbEngine` (`engines/base.py`): prompt fields, generated database spec, environment variables.
- `services/`: Docker, Compose rendering, env files, HTTP, settings, updates. `templates/`: Compose templates (`*.yml.j2`).
- `core/`: configuration, specs, fields, errors, version. `ui/`: the only place that builds prompts and consoles.
- `tests/`: pytest, mirroring the package layout.

### Rules that come back in review

- Prompts and output go through `ui/` (`ui.form()`, `ui.confirm()`); `rich.prompt`, `rich.console`, `typer.prompt` and `typer.confirm` are banned outside it by ruff.
- A new source type or option needs an engine here and the matching agent, dashboard, documentation and e2e-tests changes (see "Cross-repository changes").
- Validate user input against what the agent accepts, and refuse it in the CLI with a clear message rather than letting the agent fail later.
