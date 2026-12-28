# Dashboard

Run `minibox --local ui` on your Mac to open a read-only dashboard in your browser.
It checks apps locally and refreshes resources and recommendations every
30 seconds. Compose links open known, unrestricted routes. Public access still needs
verification from another device. For unregistered Docker containers,
ask your agent to review `minibox --local server inventory --json` privately.

Expand **Setup checklist** to follow along while you or an agent works.
It uses the same checks as `minibox --local setup --dry-run` and shows prerequisites,
reopened tasks and the next step. Choose goals with `minibox --local setup guide`.
Manual results come from checks recorded in the CLI. Refreshing the page
never marks a task complete on disk.

**Copy request** copies only the text shown above the button. Paste it into
your agent to review setup, preview a first app or ask what stopping an
app would remove. Linked services stay under Compose control. The shared
tailnet view omits requests and loopback links.

Select an app name to see who manages it, its access and memory limit,
and whether the containers or the local health check failed. The details
show a timestamped snapshot. Reopen them for the latest sample.

Run `minibox --local ui --logs` to enable on-demand summaries. Choose app logs
or, for native deployments, gateway logs. Each request classifies up to
30 recent lines. Only categories, HTTP status codes and counts reach the
browser. Unrecognized lines appear as unclassified. Use `minibox logs NAME`
in Terminal when you need the original messages.

From a laptop, run `minibox ui` after [setting up SSH](remote.md).
The page stays on your laptop. Health checks and optional log summaries run
on the selected Mac. The details view shows how to tunnel to local apps.

The temporary dashboard listens only on loopback. Keep the temporary URL private.
With `MINIBOX_ACTOR=agent`, opening the browser keeps the URL out of terminal
output. Use `minibox --local ui --no-open` to print it in a private terminal,
or `minibox --local ui --json` for one sample
without starting a server. Press Ctrl+C in Terminal to stop the dashboard.
See the [dashboard plan](dashboard-plan.md) for future iterations.

## Open from Spotlight

Install the launcher on the Mac you use. It opens the dashboard in your
default browser. No separate hosting or network sharing is required.
The CLI generates an unsigned launcher tied to its Python installation.
Install it separately on each Mac. Remove it before moving the CLI, then
reinstall it from the new location.

```sh
minibox app install --dry-run
minibox app install --apply
minibox app status
```

Press Command-Space and type **Minibox**, or drag **Minibox.app** from
your home Applications folder to the Dock. The launcher follows the saved
SSH default, falling back to this Mac only when no default is configured.
It reuses the running dashboard for that target or starts a loopback
session that closes after five minutes without requests.

Plain `minibox ui` also reuses a running dashboard. When it starts a new
one, keep the terminal open. `--logs` and `--no-open` start separate sessions.
Use `minibox app remove --apply` to remove only the launcher.

## Activity

The dashboard shows the latest five events. Filter by source or expand
to see up to 100 stored on the hosting Mac. History covers deployments, rollbacks, stops, cleanup, Compose links,
setup preferences and manual checks. Previews leave no events.

The [scheduled monitor](maintenance.md) records failed checks and
returns to health when it observes them. Dashboard refreshes never
record incidents. A passing check cannot establish when service resumed
or what fixed it. Agent labels are self-reported via `MINIBOX_ACTOR=agent`.
History is best effort and excludes raw errors, URLs and command lines.

## Keep the dashboard running

On the hosting Mac, use a stable Minibox installation. A user LaunchAgent
starts the read-only dashboard at sign-in and restarts it after a crash.
Log summaries stay disabled.

```sh
minibox --local ui install --dry-run --json
minibox --local ui install --apply
minibox --local ui status
minibox --local ui url
```

For private tailnet access, add `--share` to **both** install commands
after reviewing your tailnet grants. Tailscale Serve uses HTTPS port 8451
unless you specify `--https-port`. Keep the full URL secret. Anyone who
can reach the listener and has the link can view the dashboard. Test from
an allowed device before relying on it.

Repeat the same install command to repair a missing job or route. Serve
can outlive a login session, so remove the service before retiring the
Mac or reusing its port. Preview with `minibox --local ui remove`, then run
`minibox --local ui remove --apply`. Removal checks the exact Serve mapping first.
Reinstall to change access or rotate the URL.

## Terminal dashboard

Run `minibox` for a snapshot or `minibox status --watch` to watch live. Mochi naps
when there are no deployments. `minibox status --json` returns one host
snapshot with an `apps` array. Use `minibox list --json` for a flat inventory.

```text
  ◖ ⚡ ◗     Mac16,10 · Apple M4
 ( • ᴥ • )   Uptime 2d 4h 18m
 ╰─ᵕ──ᵕ─╯    Docker ready · 2/2 running

 App       Status    Access     Used / limit
 focus     running   local      48 / 192 MiB
 notes     running   private    92 / 512 MiB

 CPU     ██░░░░░░░░░░  17%
 Memory  ███████░░░░░  58%  16 GiB total
 Disk    ████░░░░░░░░  33%  153 GiB free

 See app URLs
 minibox status
```

Running means the containers are up. The dashboard makes no HTTP requests.
Run `minibox check` for a health report or `minibox logs focus` to investigate.
`minibox --json` includes the suggested command and its reason under `next`.

Use `minibox --help` to explore or `minibox --no-mascot` to give Mochi the day off.

## Scripts and previews

Put `--json` after the command for machine-readable output. Use `--dry-run`
to preview. Both `deploy` and `stop` act immediately without it.
Use `minibox open focus --dry-run --json` to get the URL without opening a
browser. An SSH destination lookup also needs both flags.

Power changes, schedule changes, cleanup, rollback, Docker startup and Lima
setup preview by default. Replace `--dry-run` with `--apply` after review.
For AC power changes, authorize with `sudo -v` in your terminal first.

Exit codes are 0 for success, 1 for a failed operation or check, and 2 for
command syntax errors. Check the report for advisory findings, incomplete
setup tasks and pending DNS verification even when the command succeeds.
