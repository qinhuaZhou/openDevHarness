# Contributing to OpenDevHarness

Start with the [quick start](docs/en/quickstart.md) and [dependency list](docs/en/dependencies.md). Use a trusted checkout and fictitious data.

## Test a change

Include a minimal failing case for a bug fix. For a change to a gate, cover both acceptance and rejection. Run the affected tests, then the full suite.

~~~sh
python -m unittest tests.test_gate -v
python -m unittest -v
python -m harness demo
python -m harness.rehearsal
~~~

The full suite uses local Git repositories, OpenSSL, and Node.js. Record any skips or missing dependencies. Distinguish test doubles from live service results in your change description.

## Build the source archive

~~~sh
python -m harness.bundle
~~~

The command prints the ZIP path and SHA-256 digest. Run `python -I PATH_TO_ZIP demo` to check the archive entry point. Extract to a trusted directory for the full suite. The manifest in `harness/bundle.py` explicitly lists distributable files. Add new modules, tests, or public guides there when appropriate.

The same source bytes should produce the same archive. `SHA256SUMS` checks content integrity. Publisher identity and release approval require separate verification.

## Submit a change

Describe the problem, the behavior you changed, and how you verified it. Keep English and Chinese instructions aligned. Explain any change to permissions, model inputs, external side effects, or approval policy. Keep credentials, user data, local installers, and run reports out of commits.
