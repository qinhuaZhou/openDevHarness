# Configuration

[Documentation](../README.md) · [简体中文](../zh-CN/configuration.md)

Run commands from the checkout root. Replace uppercase placeholders with your own approved values. Store credentials outside the repository.

## Check the browser environment

~~~sh
python -m harness.preflight --stage browser --exercise
~~~

Look at `stages.browser.missing` first. A missing `playwright` means Node.js could not load the package. Use a trusted installation visible to Node, optionally through `NODE_PATH`. Set `ODH_BROWSER` to an absolute executable path to select a local browser, or use the Chromium installation Playwright resolves. The probe also preserves `PLAYWRIGHT_BROWSERS_PATH`.

| Exercise | Direct command | Evidence |
| --- | --- | --- |
| `script` | `python -m harness.browser --script-only` | Form script with a simulated DOM and real loopback HTTP |
| `http` | `python -m harness.browser --api-only` | Playwright requests and persisted records |
| `ui` | `python -m harness.browser` | Browser launch, labels, layout, validation, network recovery, and registration behavior |

Only attempted checks appear in `exercises`. The preflight process passes an allowlist of environment variables to browser probes and reports fixed codes in `exercise_failures`. For `browser_permission_denied`, rerun on a host that permits sandboxed browser processes. For `browser_launch_timeout`, check browser startup. For `check_failed`, inspect the direct command locally. Keep raw diagnostics private.

## Model adapters

~~~sh
python -m harness doctor
python -m harness doctor --agent claude
~~~

The doctor checks local commands, CLI flags, and the acceptance image. It does not authenticate or invoke a model. Prepare `python:3.12-slim` on an approved Docker host before running live tasks.

| Adapter | Configuration |
| --- | --- |
| Codex | Use an authenticated CLI. `--codex-home PATH` sets an existing profile directory for the process. User configuration is ignored by default. Loading it with `--use-user-config` requires an explicit home. |
| Claude Code | Supply `ANTHROPIC_API_KEY` to the process. Review any custom `ANTHROPIC_BASE_URL` before sending data. |
| Offline | `python -m harness demo` reads known examples without using credentials. |

The following commands send material to the selected service and may incur charges. The harness never switches providers on failure.

~~~sh
python -m harness codex --case example --repairs 2 --timeout 180 --max-tokens 12000
python -m harness claude --model sonnet --repairs 1 --max-tokens 30000
~~~

- `--max-seconds` includes elapsed time between attempts and while interrupted. Cleanup can take additional time.
- `--max-tokens` checks cumulative input and output usage after each call. A call can exceed the limit. Missing usage blocks further budgeted work. Unknown cost appears as `null`.
- `--stop-repeated` stops after consecutive identical candidate digests and normalized failures.
- To resume, repeat the original invocation with `--resume runs/TASK_ID`. Keep its inputs, options, checkpoint, and candidate files intact. Wait for any previous lease to expire.

For joint front-end and back-end generation, use `python -m harness codex --brief runs/CONFIRMED_PROTOTYPE --max-tokens 30000 --repairs 1`. Supply a confirmed standalone registration prototype. Review the data transfer first. A successful paired run writes `pair.json`. Generated code requires the [isolated workflow](deployment.md).

## Benchmark

`python -m harness.benchmark` uses three fixed tasks covering registration, interval merging, and event deduplication. To compare live providers, first check both adapters and authorize sending the fixtures and feedback to both services.

~~~sh
python -m harness.benchmark --live --codex-model CODEX_MODEL --claude-model CLAUDE_MODEL --repairs 1 --max-tokens 30000
~~~

The budget applies per provider and task. Check `complete` in `blind.json` before opening `private/key.json`. Restrict the private directory separately. The three tasks exercise the workflow and cannot establish broad model rankings.

## Repository knowledge

The trusted host chooses the project and role. Keep the configuration outside the repository and replace the example commit with an actual full Git object ID.

~~~json
{
  "project": "shop",
  "role": "developer",
  "repo": "/trusted/shop",
  "commit": "0000000000000000000000000000000000000000",
  "documents": [
    {"project":"shop","roles":["developer"],"kind":"python","path":"apps/register/solution.py"},
    {"project":"shop","roles":["developer","tester"],"kind":"adr","path":"docs/registration.md"}
  ]
}
~~~

~~~sh
python -m harness.knowledge /protected/knowledge.json "register" --limit 3 --budget 4096
python -m harness.knowledge_mcp /protected/knowledge.json
~~~

Search filters permissions before reading Git content and ranks results with BM25 and symbol matches. Budgets count UTF-8 bytes. Supported kinds are `api`, `python`, `adr`, `guide`, and `defect`. Limits are 100 rules, 128 KiB per file, and 1 MiB of authorized content.

The MCP process serves one scope over stdio. The read-only `search_knowledge` tool accepts `query`, `limit`, and `budget`. Restart after configuration changes. Treat retrieved text as untrusted data.

Model context is opt-in. For approved transfers, add `"model_context":{"agent":"codex","model":"approved-model","budget":4096}` at the top level and `"send_to_model":true` on each authorized document. Then specify `--model approved-model --knowledge /protected/knowledge.json --query register` on the Codex command. Verify the actual endpoint separately. Outputs and logs may contain excerpts.
