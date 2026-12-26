# Maintain and recover

Run these commands on the hosting Mac unless working with a source backup.

## Monitoring

```sh
minibox check --strict --require hello --min-free-gib 5 --no-public --json
minibox check --security
```

Monitor exits nonzero on issues. Repeat `--require` for each expected deployment.
It checks managed containers, loopback HTTP or tunnel readiness, and free space
on the home volume. Exposure reflects declared access. Use `check NAME --manual` for
live checks from outside the Mac.

## Scheduled checks

```sh
minibox server schedule install --minutes 5 --require hello --dry-run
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
intact. For a one-off `check --strict --heartbeat`, use the environment
variable `MINIBOX_HEARTBEAT_URL` instead.

## Access review

Audit checks firewall and Remote Login status where readable, plus ownership
and permissions of the state directory and Cloudflare credentials. Check unknown
results in System Settings. Review SSH keys and firewall exceptions manually.

## Back up before replacing an app

```sh
minibox backup hello.backup
minibox restore hello.backup recovered
minibox rollback hello hello.backup --dry-run --json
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

Run `minibox server recovery` to inspect startup dependencies. Add
`--server home` to any recovery command for a configured SSH target.

1. Before planned maintenance, run `minibox server recovery begin`. This replaces
   the saved list of healthy deployments and records the boot session.
2. Restart manually when someone is available to unlock the Mac.
3. Run `minibox server recovery check --json` over SSH as soon as possible.
   Record whether a desktop session is present. Repeat after sign-in if needed.

Check exits nonzero until the boot session changes and the original deployment
versions pass monitor checks. It cannot prove that nobody signed in or that
external routes work. Verify shared URLs separately with `minibox check NAME --manual`.

[Apple supports manual FileVault unlock over SSH](https://support.apple.com/guide/security/sec8447f5049/web)
after restart on Apple silicon with macOS 26 or later, Remote Login and network
access. A loaded SSH service alone cannot confirm boot-time reachability.
Minibox never unlocks the disk or changes login settings.

[Docker Desktop startup](https://docs.docker.com/desktop/settings-and-maintenance/settings/)
can depend on sign-in. Preview `minibox server recovery start-docker` after
desktop login. Add `--apply` to [start Docker Desktop](https://docs.docker.com/reference/cli/docker/desktop/start/)
when stopped on the local desktop-linux context. This can resume other
containers too. Repeat the check once services settle.
