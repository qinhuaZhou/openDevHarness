# Architecture

[Documentation](../README.md) · [简体中文](../zh-CN/architecture.md)

OpenDevHarness has two entry points. A **task** produces a candidate implementation and a record of each attempt. A **project review** binds a proposed change to a particular Git base and destination.

~~~mermaid
flowchart TD
    Requirement --> Adapter
    Adapter --> Candidate
    Candidate --> Acceptance
    Acceptance -->|Feedback within budget| Adapter
    Acceptance -->|Accepted implementation| Review
    Prototype --> Review
    Review -->|Confirmed digest| Patch
    Patch --> Gate
    Gate -->|Local| Report
    Gate -->|Protected checks and approval| Grant
    Grant --> Receive
    Receive --> MR[GitLab merge request]
    MR --> Audit
    Audit --> Delivery[Temporary test environment]
~~~

The diagram shows the supported paths. The offline rehearsal uses a local merge and simulated approval. It skips signing and GitLab.

## How acceptance works

A single-file case supplies `requirement.md` and `acceptance.py`. The candidate provides `solution.py`. The runner imports the acceptance module and calls `unittest.defaultTestLoader.loadTestsFromModule`. Define `unittest.TestCase` classes at module scope with `test_*` methods. Keep any direct call to `unittest.main()` under the main guard.

The planned, executed, and successful counts must match and be positive. Failures, errors, skips, expected failures, and unexpected successes block acceptance. The process must exit normally and return one valid structured result bound to the candidate bytes. Printing `OK` carries no authority.

Tests and candidate code share an interpreter. A malicious candidate could manipulate observations. Use isolated execution and independent review for generated code.

## What a run preserves

| File | Purpose |
| --- | --- |
| `checkpoint.sqlite` | Transactional progress, task ownership, and lease expiry |
| `round-*.py` | Candidate bytes for individual single-file attempts |
| `report.json` | Task and round IDs, input and policy digests, timing, retry reasons, and known usage |
| `review.json` and `openapi.json` | Reviewable requirement and API contract |
| `preview.json` | Proposed project changes relative to the selected Git commit |
| `gate.json` | Completed project checks and the approval template |
| `delivery.json` | Merge identity, artifact evidence, observed behavior, and cleanup status |

Files vary by command. A completed run can return its recorded result. Resuming an interrupted task checks the inputs, policy, saved candidates, and lease. If a live call was interrupted and its outcome is unknown, the task stops to avoid duplicate charges.

## Inspect results

~~~sh
python -m harness eval runs
python -m harness.console
python -m harness.trace runs/TASK_ID
~~~

Replace `TASK_ID` with a completed development run. The trace exporter writes local OTLP JSON with a task span and one child span per attempt. It requires a version 1 report with complete timing data.

The console shows up to 500 recent reports from immediate subdirectories of `runs/`. It excludes reports larger than 1 MiB. The page is a read-only snapshot. Treat it as private because it contains run identifiers and operational statistics.

Evaluation counts completed tasks, including environment errors. Repair rate uses tasks blocked on their first round as its denominator. A missing denominator produces `null`. Keep fixture results separate from live-model results.
