# Resume development

[Status](STATUS.md) · [Handoff](HANDOFF.md) · [Original Chinese notes](internal/zh-CN/RESUME.md)

Run the following checks from the repository root.

~~~sh
python -B -m harness.preflight --stage offline_project --exercise
python -B -m harness.preflight --stage browser --exercise
python -B -m harness.live
~~~

The latest offline rehearsal passed. The last browser investigation found that Playwright HTTP worked with a local module path, but both Edge and Chrome returned `browser_permission_denied` on launch. Repeat the UI check on a host that permits sandboxed browser processes. Keep the UI gate blocked until the actual browser test passes.

Next, provision the isolated acceptance and UI images and the scanning services described in the [delivery guide](en/deployment.md). Verify refusal on failed checks before testing an authorized GitLab project. Leave existing prototype drafts for their reviewers. Public release requires a separate decision.
