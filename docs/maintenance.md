# Maintain and recover

Run these commands on the hosting Mac unless working with a source backup.

## Monitoring

```sh
minibox server monitor --require hello --min-free-gib 5 --no-public --json
minibox server audit
```

Monitor exits nonzero on issues. Repeat `--require` for each expected deployment.
It checks managed containers, loopback HTTP or tunnel readiness, and free space
on the home volume. Exposure reflects declared access. Use `server test` for
live checks from outside the Mac.

## Scheduled checks

```sh
minibox server schedule install --minutes 5 --require hello
minibox server schedule install --minutes 5 --require hello --apply
minibox server schedule status --json
minibox server schedule remove --apply
```

Install and remove preview by default. The Mac user LaunchAgent runs on load
and at intervals while signed in. Keep the installation in place. Remove
and reinstall to change settings or Python environments. Status shows the
last sample and flags a missing result or one older than two intervals.

For alerts, configure a service to notify you after missed pings. Put its
private HTTPS URL in `~/.minibox/heartbeat-url` owned by your login user
with permissions 600. Include `--heartbeat` when previewing and installing.
Successful checks send a GET without a payload. Removal leaves the URL file
intact. For a one-off `server monitor --heartbeat`, use the environment
variable `MINIBOX_HEARTBEAT_URL` instead.

## Access review

Audit checks firewall and Remote Login status where readable, plus ownership
and permissions of the state directory and Cloudflare credentials. Check unknown
results in System Settings. Review SSH keys and firewall exceptions manually.

## Back up before replacing an app

```sh
minibox backup hello.backup
minibox restore hello.backup recovered
minibox rollback hello hello.backup --json
minibox rollback hello hello.backup --apply
```

Backup reads the current source checkout. It includes a normalized manifest
and static files (24 MiB, 2048 files). Keep it private. Preserve mounted data,
credentials and images separately. Use image digests because tags can change.
Restore writes a new directory without deploying. Only use trusted backups.

Rollback requires an existing deployment with matching name and audience.
Supply the usual sharing flags on apply and the original `--data` directory
when needed. Static rollback serves a snapshot until redeploy. Source files
stay untouched. A gateway failure can still cause downtime.

For an interrupted deploy, preview `minibox server cleanup hello`.
Add `--apply` to remove only its pending Compose project and staged files.

## Recovery after a restart

[FileVault](https://support.apple.com/guide/security/sec8447f5049/web) can
require an unlock before the host is available. [Docker Desktop startup](https://docs.docker.com/desktop/settings-and-maintenance/settings/)
depends on sign-in. A boot-time runtime would still need access to encrypted
storage. Keep encryption enabled and arrange for someone to unlock and sign in
during maintenance. Before a planned restart, run
`minibox server test hello --begin-reboot`. Afterward, verify reachability
and run `minibox server test hello --pass reboot`. The check requires a
different boot session and the same deployment. It cannot determine whether
someone signed in manually.
