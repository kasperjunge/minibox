# Security

## Report a vulnerability privately

If GitHub shows **Report a vulnerability** in this repository's Security
tab, [use that private form](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).
Otherwise, open a blank issue asking “How can I contact the maintainer
privately?” Keep all details out of issues, pull requests and comments.

In private, include the Minibox version or commit, the impact and minimal
steps to reproduce with synthetic data. Omit credentials, dashboard links,
hostnames, personal paths and raw logs, even in a private report.

## What to trust during the alpha

Use a Mac you control and workloads you can recover. Review these boundaries
before giving an agent access.

- **Agent access.** An agent can run commands with the permissions you give
  it. Ask to see the target Mac, changes, intended audience and undo steps
  before approving. Follow progress with `minibox --local ui` on this Mac.
  The dashboard is read-only. Agent labels are self-reported.
- **Deployment previews.** Use `minibox --local deploy --dry-run --json` on
  this Mac. A saved SSH default can send files to another Mac even during a
  [preview](docs/remote.md#deploy-from-the-laptop). Review `public/` first.
  Using `--json` alone can still deploy.
- **Apps and data.** Use trusted images and backups. An app can read any
  data mounted into it, even with a read-only mount. Never mount a Docker socket.
- **Exposure.** Local apps bind to loopback. Other processes on the host
  can reach them, and an existing proxy may forward traffic. Verify
  [restricted access](docs/hosting.md) from both allowed and denied clients. Keep the
  full dashboard URL secret. Anyone with the link and network access to the
  listener can view the dashboard.
