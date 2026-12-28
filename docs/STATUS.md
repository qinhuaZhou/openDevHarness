# OpenDevHarness verification status

28 December 2026 · Windows development checkout · [中文记录](zh-CN/status.md) · [Documentation](README.md)

The offline workflow passed a 16-step rehearsal from the bundled registration brief to a running application. The built and running artifact digests matched and cleanup succeeded. Approval was simulated, and the form test used Node.js with a simulated DOM.

## Current scope

| Area | Local evidence | Remaining work |
| --- | --- | --- |
| Acceptance | Structured counts, candidate byte checks, and rejection cases | Isolation for adversarial candidates |
| Model adapters | Codex and Claude CLI probes, fixtures, and failure handling | Authorized live runs and cost reconciliation |
| Recovery | SQLite checkpoints, leases, retry budgets, and evaluation | Long-running workload tests |
| Verification | Tree and policy binding, scanner command and response tests | Docker, Gitleaks, Trivy, and SonarQube integration |
| GitLab | Local bare Git repositories, signatures, replay checks, and MR API doubles | Protected server hooks, SSH, approvals, and merge path |
| Test delivery | Local artifact identity, health, concurrent requests, and cleanup | Image deployment and failure cleanup on a dedicated Docker host |
| Project review | JSON, Markdown, and static HTML inputs for registration | Real browser UI checks on a permitted host |
| Benchmarks | Three offline fixtures | Authorized live comparison with both providers |
| Knowledge | Git snapshots, role filtering, retrieval, and stdio MCP | Enterprise identity and client integration |
| Distribution | Local console, traces, bilingual guides, and reproducible ZIP | Linux CI, independent scans, license review, and publication approval |

## Source archive

The local build was `OpenDevHarness-6491ded41dc98694.zip`. Its SHA-256 digest was `6491ded41dc98694d6dcc1a80d76c04350869a11be01ffce82c98ad5fbbf3620`.

Four independent extractions passed 207 tests across 27 modules with no skips. Each rebuild matched the original archive. The archive tests check relative links in the public guides and exclude Windows command and PowerShell scripts. The ZIP omits internal notes and run reports.

~~~sh
python -B verify_package.py --plan
python -B verify_package.py --jobs 4
python -B audit_package.py
~~~

Run these workspace tools only from a trusted checkout. The [regression runner](../verify_package.py) writes a report under `runs/packages/`. The [audit tool](../audit_package.py) checks the current source against the archive, manifest, group inventory, and results. Its static import inventory excludes dynamic loading, embedded scripts, transitive dependencies, and external binaries. Local reports are unsigned.

See the [handoff](HANDOFF.md) for previous results and [next steps](RESUME.md) for unresolved environment checks.
