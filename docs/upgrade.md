# Upgrade and rollback

Keep the previous installation available until you verify both ends of SSH.
Update Minibox on both machines before deploying. Older versions can preview
but cannot verify the Docker engine across connections.

## Update scripts first

| Previous invocation | Current invocation |
| --- | --- |
| `open NAME --json` | `open NAME --dry-run --json` |
| `ssh NAME --json` or `connect NAME --json` | `connect NAME --dry-run --json` |
| `setup status`, `setup resume`, `setup check` | `setup` |
| Interactive `server setup` | `setup guide` for goals, `setup power` for a preview |
| `server status`, `top` | `status`, `status --watch` |
| Flat app inventory | `list --json` or the `apps` array in `status --json` |
| `checkup`, `verify NAME` | `check`, `check NAME` |
| `server monitor`, `server audit`, `server test NAME` | `check --strict`, `check --security`, `check NAME --manual` |
| `lima` | `headless` |

Keep the compatibility commands available for older SSH clients. Update
installed copies of the Minibox agent skill. A linked skill follows this checkout.

## Keep running apps in place

Minibox prefers `~/.minibox` and `minibox.yaml`. When absent it reads
`~/.homedeploy` and `homedeploy.yaml`. Avoid creating an empty second state
directory. If both directories already exist, inspect them before proceeding.

No rename is required. To adopt the new names optionally, create relative
symlinks from the unused new names to the existing originals in their
respective directories. Keep the originals in place for mounted files,
deployment paths, SSH aliases, setup progress and monitor configuration.
To roll back, remove only the links you created and use the prior installation.

Compare `minibox status --json`, `minibox check --json` and
`minibox server schedule status --json` before and after. The
`org.minibox.monitor` LaunchAgent runs `minibox.schedule` with the Python
executable saved at install time. If moving Python, record the settings and
[reinstall the schedule](maintenance.md#scheduled-checks) before retiring
the old interpreter. Keep Lima boot registration separate.
