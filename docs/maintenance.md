# Maintain and recover

Run these commands on the hosting Mac unless working with a source backup.

## Monitoring

```sh
homedeploy server monitor --require hello --min-free-gib 5 --no-public --json
homedeploy server audit
```

Monitor exits nonzero on issues. Repeat `--require` for each expected deployment.
It checks managed containers, loopback HTTP or tunnel readiness, and free space
on the home volume. Exposure reflects declared access. Use `server test` for
live checks from outside the Mac.

For alerts, configure an external service to notify you after missed pings.
Give your scheduler the private HTTPS URL in `HOMEDEPLOY_HEARTBEAT_URL` and
run monitor with `--heartbeat` every five minutes. Allow time for retries.
Only successful checks send a GET without a payload. Test alerts by pausing
the schedule. Homedeploy installs no background service.

Audit checks firewall and Remote Login status where readable, plus ownership
and permissions of the state directory and Cloudflare credentials. Check unknown
results in System Settings. Review SSH keys and firewall exceptions manually.

## Back up before replacing an app

```sh
homedeploy backup hello.backup
homedeploy restore hello.backup recovered
homedeploy rollback hello hello.backup --json
homedeploy rollback hello hello.backup --apply
```

Backup reads the current source checkout. It includes a normalized manifest
and static files (24 MiB, 2048 files). Keep it private. Preserve mounted data,
credentials and images separately. Use image digests because tags can change.
Restore writes a new directory without deploying. Only use trusted backups.

Rollback requires an existing deployment with matching name and audience.
Supply the usual sharing flags on apply and the original `--data` directory
when needed. Static rollback serves a snapshot until redeploy. Source files
stay untouched. A gateway failure can still cause downtime.

For an interrupted deploy, preview `homedeploy server cleanup hello`.
Add `--apply` to remove only its pending Compose project and staged files.

## Recovery after a restart

[FileVault](https://support.apple.com/guide/security/sec8447f5049/web) can
require an unlock before the host is available. [Docker Desktop startup](https://docs.docker.com/desktop/settings-and-maintenance/settings/)
depends on sign-in. A boot-time runtime would still need access to encrypted
storage. Keep encryption enabled and arrange for someone to unlock and sign in
during maintenance. Verify recovery with `homedeploy server test hello`.
