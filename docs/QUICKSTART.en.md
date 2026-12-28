# Run OpenDevHarness locally

Start in a trusted checkout with Python 3.11 or later. The first exercise uses only the standard library. On Windows, py -3 can replace python.

## Follow a repair

~~~sh
python -m harness demo
python -m harness demo --repairs 0
python -m harness eval
python -m harness.console
~~~

The first run reproduces duplicate account creation under concurrent requests. The acceptance suite blocks the broken fixture. The bundled fix should pass on the next attempt. The second command disables repairs and should exit with code 1. Open runs/console.html to inspect the local snapshot. Pass a completed task directory to python -m harness.trace to export an OTLP JSON file locally.

## Review a change

~~~sh
python -m harness.prototype example/registration.md
python -m harness.project /path/to/sample --prototype example/registration.md
~~~

The second command expects a local Git repository with a committed main branch. Review the original brief, test mapping and API contract in review.json and openapi.json. Inspect preview.json for the project diff. Verify the base commit and destination. If you agree, repeat the same command with --confirm followed by the full review digest. A changed input requires another review.

## Exercise local delivery

~~~sh
python -m harness.browser --script-only
python -m harness.delivery
python -m harness.benchmark
python -m unittest -q
~~~

The first command uses Node.js, a simulated DOM and real loopback HTTP. The delivery rehearsal uses Git, a Python zipapp and SQLite. It expects one successful registration and one event. The benchmark exercises three fixed fixtures offline. Its scores describe these fixtures only. Integration tests need Git and OpenSSL.

## External services

Run python -m harness doctor and python -m harness.live to check prerequisites without uploading code. Live model calls may incur charges. Only use approved projects and isolated verification environments. Never distribute credentials, private source or run directories. The local reports cannot authorize a deployment. See the [main guide](../README.md) for the separate signing and receiving steps.
