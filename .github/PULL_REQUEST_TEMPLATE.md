<!--
Title: Conventional Commit form, one clear sentence that says what changes,
for example "fix(database): refuse Db2 and Supabase sources on agents older than 1.29.0".
Write for a reviewer who has not seen the work. Remove the sections that do not apply.
-->

## Summary

<!-- What changes and why, in two or three plain sentences. Link the issue: Closes #123. -->

## Changes

-

## Before / after

<!-- Behaviour, output or screenshots before and after. For a bug: how it was reproduced. -->

| Before | After |
|---|---|
|  |  |

## Risk

<!-- What could break, who is affected (new installs, upgrades, older agents), how to roll back. -->

## How it was checked

- [ ] `uv run ruff check .` and `uv run ruff format --check .` pass
- [ ] `uv run mypy` passes
- [ ] `uv run pytest` passes
- [ ] Tested from source: <!-- uv run main.py … -->

## Cross-repo impact

<!-- Changes needed in other Portabase repositories (dashboard, agent, CLI, documentation, e2e-tests), with links to their pull requests. Write "None" if there are none. -->

## AI assistance

<!-- Mandatory. Tick one. -->

- [ ] No AI assistance
- [ ] AI-assisted: <!-- tool and model, and what it did: code, tests, documentation, review, this description -->

## Checklist

- [ ] The title follows Conventional Commits and says what changes
- [ ] The pull request targets `main`
- [ ] Documentation updated (EN + FR), or the page change described under "Cross-repo impact", if user-visible behaviour changed
- [ ] Prompts and console output go through `ui/`
- [ ] I reviewed every change, including the parts written by an AI
