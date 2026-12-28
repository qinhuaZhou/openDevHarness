# OpenDevHarness

[English](README.md) · [简体中文](README.zh-CN.md) · [Quick start](docs/en/quickstart.md) · [Documentation](docs/README.md)

OpenDevHarness is a Python toolkit for testing how AI-generated code moves from a requirement to a reviewed change. It records each repair attempt, checks the candidate against an acceptance suite, and lets you rehearse delivery in a temporary Git repository.

**Version 0.1.0 · Experimental · [Apache-2.0](LICENSE)**

## Watch a repair in two rounds

Run this from a trusted checkout with Python 3.11 or later. The demo uses the standard library and bundled code. It needs no API key or network connection.

~~~sh
python -m harness demo
~~~

On Windows, you can use `py -3` in place of `python`. Look for these two results in the output.

| Round | Result | What happened |
| --- | --- | --- |
| 0 | `BLOCKED` | Two concurrent requests create duplicate accounts and duplicate events. |
| 1 | `PASS` | A database uniqueness constraint and a transaction allow only one registration to succeed. |

Open the printed run directory and compare `round-0.py` with `round-1.py`. The acceptance results are in `report.json`. Both implementations are fixtures, so the outcome is reproducible without calling a model.

## Rehearse a multi-file change

With Git and Node.js available, run the following commands from the same directory.

~~~sh
python -m harness.preflight --stage offline_project --exercise
python -m harness.rehearsal
python -m harness.console
~~~

The rehearsal reads [a registration brief](example/registration.md), generates a five-file patch, simulates approval, and merges the change in a disposable repository. It checks the merged tree, builds the application, serves it on loopback, and sends concurrent registration requests.

Inspect `runs/<id>/delivery.json` for `status`, `cleaned`, and the built and running artifact digests. Open `runs/console.html` to explore recent runs. Regenerate the page to refresh it.

**Scope.** The rehearsal uses a simulated DOM and a real HTTP service. It leaves existing drafts untouched and creates no remote branch. The project workflow currently supports the registration example. Other tasks can use the single-file acceptance workflow.

## Choose a workflow

| Goal | Where to start |
| --- | --- |
| Review a Markdown, JSON, or static HTML prototype | [Quick start](docs/en/quickstart.md) |
| Understand the acceptance suite, checkpoints, and evidence | [Architecture](docs/en/architecture.md) |
| Configure Codex, Claude Code, budgets, or knowledge retrieval | [Configuration](docs/en/configuration.md) |
| Check prerequisites for a specific stage | [Dependencies](docs/en/dependencies.md) |
| Review a project patch, sign a candidate, or audit a merge | [Delivery guide](docs/en/deployment.md) |
| Run tests or build the source ZIP | [Contributing](CONTRIBUTING.md) |

## Before using external services

Run the bundled examples only from a trusted checkout. The offline demo executes code on your machine. Keep generated implementations in the isolated workflow. A local pass cannot authorize a push or deployment.

Live model calls can incur charges and transmit requirements, code, and diagnostics. Scanners can upload source to configured services. Review destinations and permissions first. Keep credentials, private code, and `runs/` outside public repositories.

See the [change log](CHANGELOG.md) for the current development scope.
