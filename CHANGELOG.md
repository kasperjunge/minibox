# Release notes

## 0.1.0 · Alpha

Ask your agent to [set up Minibox](README.md#quickstart) on a Mac with
Docker Desktop. Follow progress on the private dashboard, review the
deployment preview in chat and try a local Focus timer. The dashboard can
copy a request for your agent to explain a change or preview a stop.

- Host static sites and [compatible HTTP images](docs/hosting.md#deploy-an-image).
  New apps use loopback. Sharing requires an explicit audience.
- Inspect service health, observed routes and recent activity. Agent labels
  are self-reported. The dashboard stays read-only.
- Use `--local` for this Mac. A saved SSH server can receive files even
  during a deployment preview. Use matching revisions on both Macs.

### Compatibility and limits

The CLI targets macOS and Python 3.13. Install from a trusted checkout
with uv. Commands and JSON fields may change during the alpha. Existing
homedeploy manifests and state remain supported. See [upgrades](docs/upgrade.md).

SSH, Compose monitoring and sharing are in beta. Verify access from real
clients. [Recovery](docs/maintenance.md#recovery-after-a-restart) and
[before-login hosting](docs/lima.md) are experimental. Local edits may
briefly serve partial content. A failed gateway replacement can cause
downtime. Keep backups before updating an app.
