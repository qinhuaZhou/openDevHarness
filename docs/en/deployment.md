# Review, verification, and test delivery

[Documentation](../README.md) · [简体中文](../zh-CN/deployment.md)

For an offline walkthrough, use `python -m harness.rehearsal`. The steps below describe individual operations for a trusted test repository. Replace `REPO` with its local path and `runs/PROJECT_ID` with the confirmed export directory. The protected operations require separate administrator approval.

## 1. Review a proposed change

~~~sh
python -m harness.project REPO --prototype example/registration.md
python -m harness.review_page runs/DRAFT_ID --repo REPO
~~~

The default target is `main` and the default prefix is `apps/registration`. Only committed bytes enter the preview. The temporary worktree may create Git objects but leaves the original branch, index, and working tree unchanged.

Inspect `review.json`, `preview.json`, and `openapi.json`. Check the original brief, test mapping, base commit, path, file replacements, and diff. Use `example/prototype.json` or `example/registration.html` for other supported input formats. Static HTML import extracts labels and button text without executing scripts. The checkbox simulates verification. Use fictitious phone numbers.

After reviewing the full SHA-256 digest, repeat the project command with `--confirm REVIEW_DIGEST`. The confirmed export includes `project.patch`. Review again if the base, input, or candidate changes.

To import a successful model run, add `--candidate runs/TASK_ID` during preview and confirmation. Use the same prototype as the generation task. Model implementations require Docker and a trusted `ODH_UI_IMAGE` pinned to a full `sha256:…` image ID. The image must support Python, Node.js, Playwright from `/app`, and sandboxed Chromium as a non-root user.

## 2. Check the candidate locally

~~~sh
python -m harness.project_gate REPO runs/PROJECT_ID
python -m harness.project_mr REPO runs/PROJECT_ID
~~~

The gate checks the patch and complete Git tree. For the built-in template it checks Python syntax, runs registration acceptance, and exercises the form script. Local template checks avoid executing the existing project's tests. Snapshots allow up to 5,000 files and 64 MiB in total. Symlinks, submodules, and conflicting paths block the check.

Inspect `gate.json`. `LOCAL_PASS` supports review only. The second command previews a merge request and leaves GitLab unchanged.

## 3. Configure protected verification

Use a dedicated test project. Separate the author, approver, signer, publisher, and receiver permissions. The reviewer must verify the repository ID, target, base, complete tree, destination, review digest, suite, and policy in `approval_template`. Replace the repository placeholder with the numeric project ID as a string. Distribute the approved `config.json` independently of the candidate.

Provide Docker, the acceptance image, Gitleaks, Trivy, and SonarScanner. Set `SONAR_HOST_URL` to an approved HTTPS endpoint with branch analysis, `ODH_SONAR_PROJECT` to its project key, and `SONAR_TOKEN` through a secret store. Sonar analysis sends code to that endpoint. Trivy may fetch vulnerability data.

~~~sh
python -m harness.preflight --stage sign_template --exercise
python -m harness.preflight --stage sign_generated
~~~

Choose the relevant stage. Strict checks require project tests, registration probes, full browser checks, and scans. A missing service blocks authorization. Test counts must be positive, complete, and free from skips or failures.

### Sign on a separate host

The administrator controls the code, working directory, environment, and every argument. Keep the private key inaccessible to the project and receiver. The signer uses `config.json`, `public.pem`, `grants/`, and `signer.sqlite`. Use one writer and a filesystem that supports hard links.

~~~sh
python -B -m harness.signer --repo /trusted/repo --folder /trusted/confirmed --protected /protected/approval --key /private/signing.pem
~~~

Send one JSON object containing only `review` with the 64 lowercase hexadecimal digits, then close stdin. Maximum input is 512 bytes. The signer repeats strict verification and verifies the signature. `AUTHORIZED` indicates a new grant. `EXISTING` can include an already consumed grant. An administrator can request `--renew-expired` after expiry, which repeats verification. A failure returns `BLOCKED`.

The underlying operator command is `python -m harness.project_gate REPO runs/PROJECT_ID --authorize --config CONFIG --key KEY --grants GRANTS`. It creates local objects and grant files. It does not push. The v3 grant binds the candidate, target, review, and tree for at most 300 seconds from the start of verification.

### Enforce receipt

Configure a dedicated pre-receive hook to invoke `python -m harness.receive PROTECTED_DIR` while preserving Git's quarantine environment. Supply approved configuration, `public.pem`, and `grants/<commit>.json` with its matching `.sig`. The receiver records consumption in `used.sqlite` before Git updates refs. Reconcile uncertain transfers against the actual remote SHA before retrying.

The sample hook restricts candidate branches. Installing it globally can block ordinary pushes and merges. Configure and test a separate protected merge path.

## 4. Submit to an isolated GitLab project

The publisher needs read-only approval and grant files plus an administrator-managed `destination.json`. The publisher does not need the private key.

~~~json
{"server":"https://gitlab.invalid","project":7,"ssh_url_to_repo":"git@gitlab.invalid:lab/sample.git"}
~~~

Check that `origin` has one approved SSH push URL matching GitLab. Run the local check first.

~~~sh
python -m harness.project_mr REPO runs/PROJECT_ID --check-grant --protected APPROVED_DIR
~~~

Only after explicit authorization, the following command can create a remote branch and open a merge request.

~~~sh
python -m harness.project_mr REPO runs/PROJECT_ID --submit --protected APPROVED_DIR --token-file TOKEN_FILE
~~~

`OPENED` includes the project-local MR number. The command can reuse a matching branch and open MR. On exit code 2, inspect remote state before retrying. Submission does not merge or deploy.

## 5. Audit and exercise a merge

Preserve a consistent snapshot of the receiver's consumption database, signed evidence, public key, configuration, destination, and original policy. Add an approved `approval.json` such as `{"rule":"QA","minimum":2,"approvers":[5,6,7]}`.

~~~sh
python -m harness.project_audit REPO runs/PROJECT_ID MERGE_SHA --iid 20 --protected AUDIT_DIR --token-file READ_TOKEN_FILE
~~~

This read-only audit checks the merge parents and tree, signed receipt, project and branch identities, candidate pipeline, and independent approvals. `AUDITED` describes historical evidence. It grants no permission to resubmit.

For the trusted template, run `python -m harness.project_delivery REPO runs/PROJECT_ID MERGE_SHA`. For generated code, append `--isolated`. The delivery check validates the merged tree and exercises the packaged service. It does not query GitLab approvals.

### Optional temporary image test

Use a dedicated local Docker daemon in the default context. The approved UI base image must have no declared volumes or entrypoint. An administrator must provide `deployment.json` binding `environment` to `ephemeral-test`, `project`, `iid`, `merge_commit`, and `base_image` to the approved values.

~~~sh
python -m harness.test_environment REPO runs/PROJECT_ID MERGE_SHA --iid 20 --protected AUDIT_DIR --token-file READ_TOKEN_FILE --deploy-test
~~~

The command audits the merge, assembles and scans a temporary image, tests it by image ID with networking disabled, and repeats the audit. Inspect cleanup status after every run. Interrupted jobs can leave resources behind. Keep this workflow off production daemons.

## Single-file alternatives

`python -m harness.delivery` exercises a local single-file delivery. `python -m harness.mr REPO runs/TASK_ID --target main` previews a root-level `solution.py` change against an existing project. Its checks cover the registration example.

`python -m harness.live` checks local prerequisites with a temporary Git fixture. Adding `--live` uploads the example for analysis on `candidate/t04-smoke`. Avoid concurrent analyses on that branch. `harness verify` checks a dedicated candidate repository whose tree contains only `solution.py`. Its receipt is unsigned. `harness publish` repeats verification and can push to an external candidate repository. Keep that route separate from multi-file grants.
