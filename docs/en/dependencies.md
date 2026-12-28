# Dependencies

[Documentation](../README.md) · [简体中文](../zh-CN/dependencies.md)

Start with Python 3.11 or later. The bundled repair demo uses only the Python standard library, including SQLite. Add tools for the workflows you intend to run.

| Workflow | Additional requirements |
| --- | --- |
| Project rehearsal | Git and Node.js with built-in `fetch` |
| Local signing and receive tests | Git and OpenSSL |
| Browser API checks | Node.js and the `playwright` package |
| Full UI checks | Playwright plus a Chromium-compatible executable with permission to launch |
| Live generation | Codex CLI or Claude Code, approved credentials, Docker with Linux containers, and the acceptance image |
| Generated front end | Administrator-provided UI image pinned by SHA-256 image ID |
| Strict checks | Gitleaks, Trivy, SonarScanner, and a SonarQube instance with branch analysis |
| External submission | GitLab API access, SSH, protected approval files, and a server-side receive hook |

The local Windows development environment used Python 3.14.4, Git 2.52.0.windows.1, and Node.js 24.15.0. These versions describe one environment. The source ZIP excludes third-party executables, images, and browser binaries.

## Check one stage

~~~sh
python -m harness.preflight --stage offline_project --exercise
python -m harness.preflight --stage browser --exercise
python -m harness.preflight --stage sign_template
~~~

Other selectors are `codex`, `claude`, `generated_project`, `sign_generated`, and `publisher_tools`. Omit `--stage` to inspect all stages. Missing prerequisites or failed exercises return exit code 1. `AVAILABLE` covers local checks only. Network access, credentials, and server permissions still require separate verification.

## Distribution

The project uses the [Apache License 2.0](../../LICENSE). Review third-party terms, provenance, notices, and redistribution rights separately. Before release, inspect the exact archive, scan for secrets and vulnerable dependencies, test on supported platforms, and obtain publication approval.
