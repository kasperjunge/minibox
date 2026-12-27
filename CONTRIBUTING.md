# Contributing to Minibox

Try asking an agent to set up Minibox. Tell us where you lost track of what
it was doing, what you wanted to inspect or what you needed to undo.
Reports, documentation fixes and regression tests all help.

Use synthetic examples. Leave credentials, identities, paths, hostnames,
dashboard links and raw logs out of issues, commits and screenshots.
Report [security concerns privately](SECURITY.md).

## Find the right place

- [The skill](skills/minibox/SKILL.md) guides agents. [The site](docs/index.html)
  prepares prompts and setup plans.
- [CLI commands](src/minibox/commands) use [targets](src/minibox/targets.py)
  for local and SSH operations. [The runtime](src/minibox/runtime.py) manages deployments.
- [The web dashboard](src/minibox/web) shows [read-only snapshots](src/minibox/ui.py).
  [The terminal dashboard](src/minibox/dashboard.py) suggests the next command.

Keep manifests flat and strict, default to loopback and preserve explicit
approval for sharing. For CLI changes, check both human output and `--json`.
Update agent instructions and user-facing guidance when behavior changes.

## Offline checks

From the repository root, install the locked dependencies with
[uv](https://docs.astral.sh/uv/) and Python 3.13. The JavaScript tests use
Node.js and its built-in test runner.

```sh
uv sync --locked --python 3.13
uv run pytest
uv run ruff check .
uv run ruff format --check .
node --test tests/*.test.mjs
```

Keep tests offline by default. Use temporary state and simulate external
services. Describe the behavior you changed and which checks you ran.
Report live verification separately.

## Optional live check

On a test Mac with Docker Desktop, the smoke test starts a disposable
loopback site and may pull images. It checks HTTP content, edits,
redeployment, rollback and cleanup. It does not verify SSH or sharing.

```sh
MINIBOX_SMOKE=1 uv run pytest tests/test_docker_smoke.py
```

## Preparing a release

Check the [release notes](CHANGELOG.md) against the package version.
Run CI, build with `uv build`, install the wheel in a clean environment
and follow the [agent walkthrough](skills/minibox/references/first-run.md).
Verify the app from the dashboard, preview stopping it and confirm cleanup.

Before publication, review every ref to be published, including commit
emails, assets, issues and Actions logs. Run `gitleaks git --redact` locally.
Keep private history out of the public branch. Tag only the tested commit.
Confirm [private reporting](SECURITY.md) works before announcing the project.
Publishing a package or website is a separate decision.
