# Maintainer handoff

[Current status](STATUS.md) · [Next steps](RESUME.md) · [Original Chinese work log](internal/zh-CN/HANDOFF.md)

## 2026-12-28 · English documentation

The default README and documentation index now open in English. The full Chinese reference remains in [README.zh-CN.md](../README.zh-CN.md). Both languages have guides for getting started, architecture, configuration, delivery, and dependencies.

The source archive includes both sets of guides and no longer requires the ignored `demo.cmd` launcher. The archive test checks internal Markdown links and excludes `.cmd` and `.ps1` files. The previous Chinese handoff and resume records are preserved under `docs/internal/zh-CN/`.

The four-group regression passed 207 tests. The extracted demo produced `BLOCKED` followed by `PASS`. With zero repairs it exited 1 as expected. The offline project preflight, 16-step rehearsal, and console generation passed. No live models, remote pushes, or deployments were used for this documentation change.

For future entries, record the affected workflow, reproduction commands, results, scope of test doubles, and remaining blockers. Keep private data out of the log.
