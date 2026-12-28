# Run OpenDevHarness locally

[English guide](../../README.md) · [简体中文](../zh-CN/quickstart.md) · [Dependencies](dependencies.md)

Start in a trusted checkout with Python 3.11 or later. The first exercise uses only the standard library. On Windows, you can use `py -3` in place of `python`.

## Follow a repair

~~~sh
python -m harness demo
python -m harness eval
python -m harness.console
~~~

The first run reproduces duplicate account creation under concurrent requests. The acceptance suite blocks the broken fixture. The bundled fix should pass on the next attempt. Open `runs/console.html` to inspect the local snapshot. Pass a completed task directory to `python -m harness.trace` to export an OTLP JSON file locally.

To see what happens when repairs are disabled, run `python -m harness demo --repairs 0` separately. Expect `BLOCKED` and exit code 1.

## Review a change

~~~sh
python -m harness.prototype example/registration.md
python -m harness.project /path/to/sample --prototype example/registration.md
~~~

Replace `/path/to/sample` with a trusted local Git repository that has a commit on `main`. Review the original brief, test mapping, and API contract in `review.json` and `openapi.json`. Inspect `preview.json` for the project diff. Verify the base commit and destination. If you agree, repeat the same command with `--confirm` followed by the full review digest. A changed input requires another review.

## Exercise local delivery

~~~sh
python -m harness.browser --script-only
python -m harness.delivery
python -m harness.benchmark
python -m unittest -q
~~~

The first command uses Node.js, a simulated DOM and real loopback HTTP. The delivery rehearsal uses Git, a Python zipapp and SQLite. It expects one successful registration and one event. The benchmark exercises three fixed fixtures offline. Its scores describe these fixtures only. Integration tests need Git and OpenSSL.

## External services

Run `python -m harness doctor` and `python -m harness.live` to check prerequisites without uploading code. Live model calls may incur charges. Only use approved projects and isolated verification environments. Never distribute credentials, private source, or run directories. Local reports cannot authorize a deployment. See the [delivery guide](deployment.md) for the separate signing and receiving steps.
