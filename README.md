<p align="center">
  <img src="docs/assets/mochi.png" width="192" alt="Mochi the hamster peeking out of a Mac mini">
</p>

<h1 align="center">minibox</h1>
<p align="center">
  <strong>Your own little cloud.</strong><br>
  Deploy websites and Docker apps to your Mac mini from the terminal.
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#dashboard">Dashboard</a> ·
  <a href="#choose-who-gets-in">Sharing</a> ·
  <a href="docs/remote.md">Remote deploys</a> ·
  <a href="docs/maintenance.md">Recovery</a>
</p>

**Close your laptop. Your apps keep running on the Mac mini.**

Host a personal dashboard, share a prototype with your team, or check a
[TensorBoard run](examples/tensorboard) from the couch. Give minibox a
folder of static files or a Docker image. It handles Docker Compose,
resource limits and health checks. **Only the Mac can reach a new app** until you share it.

## Quickstart

Start [Docker Desktop](https://www.docker.com/products/docker-desktop/) on
your Mac mini and install [uv](https://docs.astral.sh/uv/). From the repository root, run

```sh
uv tool install --python 3.13 .
minibox
cd ..
```

The dashboard suggests one next step. If Docker is unavailable, run
`minibox check`. For optional power, SSH and recovery checks, run
`minibox setup guide`. Otherwise try a local 25-minute focus timer.

```sh
mkdir focus && cd focus
minibox init --template focus
minibox deploy --dry-run --json
```

Check that access is local and the name is unused. Then run

```sh
minibox deploy
minibox open focus
minibox
```

The preview port is provisional. `minibox open focus` opens the final URL.

Here’s the entire `minibox.yaml` for your timer.

```yaml
name: focus
access: local
```

Edit `public/index.html` and refresh. Run `minibox stop focus` when you're
done. Your source files stay in place.

<details>
<summary><strong>Try a different starter or bring your own image</strong></summary>

Run `minibox init --list` to browse offline. Start each project in a fresh directory.

| Start with | Run |
| --- | --- |
| A blank canvas for HTML and CSS | `minibox init` |
| A bookmark dashboard saved in your browser | `minibox init --template links` |
| A focus timer with five-minute breaks | `minibox init --template focus` |
| A locally built Docker image | `minibox init notes --image notes:local --port 8080` |

For automatic local redeploys, preview with `minibox watch --dry-run --json`,
then run `minibox watch`. It watches the manifest and, for static sites,
`public/`. Rebuild changed images yourself. Ctrl+C stops the watcher.

Images run without root, with a read-only filesystem and no outbound network
access. Check [image requirements and data mounts](docs/hosting.md#deploy-an-image).

</details>

## Use an agent

The [Minibox skill](skills/minibox/SKILL.md) guides an agent through server
setup, deployment and troubleshooting. To install it for Codex, run these
commands from the repository root and keep the checkout in place.

```sh
mkdir -p ~/.agents/skills
ln -sh "$PWD/skills/minibox" ~/.agents/skills/minibox
```

To pair a laptop, ask "Use $minibox to connect this laptop to my Mac mini
and make it my default server." The agent checks Tailscale, SSH and Docker.
Once paired, run `minibox` for the remote dashboard or `minibox --local`
for this Mac. See [remote setup](docs/remote.md) for manual steps.

On the hosting Mac, try “Use $minibox to resume setup on my Mac mini.
Check what already works, preview power changes and tell me which steps
need my help. Keep my apps local.”

The agent uses the saved checklist, verifies changes and leaves manual
tests pending until someone confirms the result. To inspect a proposed plan
without saving it, run `minibox setup --plan plan.yaml --dry-run --json`.
On the host, `minibox setup power --only sleep --dry-run --json`
previews just idle sleep. Substitute `autorestart` for power recovery.

## Dashboard

Run `minibox ui` on your Mac to open a read-only dashboard in your browser.
It checks apps locally and refreshes resources and recommendations every
30 seconds. Compose links open health endpoints. Public access still needs
verification from another device.

Expand **Setup checklist** to follow along while you or an agent works.
It uses the same checks as `minibox setup --dry-run` and shows prerequisites,
reopened tasks and the next step. Choose goals with `minibox setup guide`.
Manual results come from checks recorded in the CLI. Refreshing the page
never marks a task complete on disk.

Select an app name to see who manages it, its access and memory limit,
and whether the containers or the local health check failed. The details
show a timestamped snapshot. Reopen them for the latest sample.

Run `minibox ui --logs` to enable on-demand summaries. Choose app logs
or, for native deployments, gateway logs. Each request classifies up to
30 recent lines. Only categories, HTTP status codes and counts reach the
browser. Unrecognized lines appear as unclassified. Use `minibox logs NAME`
in Terminal when you need the original messages.

From a laptop, run `minibox ui` after [setting up SSH](docs/remote.md).
The page stays on your laptop. Health checks and optional log summaries run
on the selected Mac. The details view shows how to tunnel to local apps.

The dashboard listens only on loopback. Keep the temporary URL private.
Use `minibox ui --no-open` to print it, or `minibox ui --json` for one sample
without starting a server. Press Ctrl+C in Terminal to stop the dashboard.
See the [dashboard plan](docs/dashboard-plan.md) for future iterations.

### Activity

The dashboard shows the latest five events. Filter by source or expand
to see up to 100 stored on the hosting Mac. History starts with this
version. It covers deployments, rollbacks, stops, cleanup, Compose links,
setup preferences and manual checks. Previews leave no events.

The [scheduled monitor](docs/maintenance.md) records failed checks and
returns to health when it observes them. Dashboard refreshes never
record incidents. A passing check cannot establish when service resumed
or what fixed it. Agent labels are self-reported via `MINIBOX_ACTOR=agent`.
History is best effort and excludes raw errors, URLs and command lines.

### Keep the dashboard running

On the hosting Mac, use a stable Minibox installation. A user LaunchAgent
starts the read-only dashboard at sign-in and restarts it after a crash.
Log summaries stay disabled.

```sh
minibox ui install --dry-run --json
minibox ui install --apply
minibox ui status
minibox ui url
```

For private tailnet access, add `--share` to **both** install commands
after reviewing your tailnet grants. Tailscale Serve uses HTTPS port 8451
unless you specify `--https-port`. Keep the full URL secret. Anyone who
can reach the listener and has the link can view the dashboard. Test from
an allowed device before relying on it.

Repeat the same install command to repair a missing job or route. Serve
can outlive a login session, so remove the service before retiring the
Mac or reusing its port. Preview with `minibox ui remove`, then run
`minibox ui remove --apply`. Removal checks the exact Serve mapping first.
Reinstall to change access or rotate the URL.

### Terminal dashboard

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

### Scripts and previews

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

## See what the mini hosts

Pair once with `minibox server pair mini` using a [trusted SSH alias](docs/remote.md).
Update both installations for discovery. Run these read-only commands from the laptop.

```sh
minibox server inventory
minibox server routes
minibox inspect notes
```

The inventory includes running Docker containers and unmatched routes. Minibox
matches Tailscale Serve, Funnel and local Cloudflare tunnel rules to unique
loopback ports. A configured hostname alone cannot verify reachability or
an edge access policy. Restricted links show the domain without private paths.
No registration or routing changes occur.

Save `minibox server routes --json > routes.json` privately. Later run
`minibox server routes --against routes.json` to see additions and removals.

## Already running Docker Compose?

Keep the existing containers, writable volumes and routes. On the host,
link a service for status, logs and health checks. Use its Compose project
and service names if they differ from the Minibox name.

```sh
minibox server compose notes --project tools --service notes --health-path /health --dry-run --json
minibox server compose notes --project tools --service notes --health-path /health --apply
minibox check notes
minibox logs notes
```

The service needs one running container with a single TCP port published
on IPv4 loopback. Choose a safe GET path returning 2xx without credentials.
The registration keeps the host health endpoint for probes. Compose retains
control. `external` in legacy JSON identifies a link. Use `managed_by`,
`exposure` and `routes` in status for observed access.
Use Compose to update or stop the service.
`minibox server compose notes --remove --apply` only forgets the link.

## Choose who gets in

Want the timer on your laptop? Keep it local. [Set up SSH](docs/remote.md)
and open a temporary tunnel to your saved Mac.

```sh
minibox tunnel focus --open
```

Press Ctrl+C to disconnect. For a shell on the Mac, run `minibox connect`.

To share with others, stop the app before changing `access` in `minibox.yaml`.
Follow the [hosting guide](docs/hosting.md) and preview with
`minibox deploy --dry-run --json` before confirming the audience.

| Access | Who can reach it | Deploy with |
| --- | --- | --- |
| `local` | Processes on the Mac | `minibox deploy` |
| `private` | Allowed tailnet users via Tailscale Serve | `minibox deploy --share` |
| `protected` | People allowed by your Cloudflare Access policy | `minibox deploy --protect HOSTNAME` |
| `public` | Anyone on the internet | `minibox deploy --publish HOSTNAME` |

For Cloudflare deployments, Minibox checks public DNS, local DNS and HTTPS
from the computer running the command. If DNS is still catching up, retry
with `minibox check NAME` (add `--server ALIAS` for SSH). The app stays running.
Verify shared access from another device too.

## Keep the Mac running

Run `minibox setup guide` to choose personal or dedicated use, laptop
management over SSH, private sharing with Tailscale, custom domains with
Cloudflare and recovery tests. Sharing goals check prerequisites only.
Publishing still requires explicit authorization.

Save the answers for another Mac or import them without prompts.

```sh
minibox setup guide --export plan.yaml
minibox setup --plan plan.yaml --json
```

The flat plan holds `profile` plus four booleans named `ssh`, `private`,
`domain` and `recovery`. Import replaces preferences. Omitted sharing and SSH
goals default off and omitted recovery defaults on. With `--server ALIAS`,
plan files stay on the client and the host saves preferences and progress.
Exports exclude host details and test results. Choose a new filename.

Run `minibox setup` to see your checklist. It refreshes live checks and
saves progress on the host without changing system settings or deployments.

```sh
minibox setup --dedicated
minibox setup next
minibox setup --json
```

Without a plan or guide, the first run defaults to personal use. Choose `--dedicated` to include AC
power and Docker sign-in checks or `--personal` to switch back. Add
`--server ALIAS` for a saved Mac. Instructions refer to the hosting Mac.

Each run rechecks prerequisites and shows what reopened since the previous
run. `minibox setup next` highlights
one task. JSON includes all tasks, dependencies, progress, advisory reviews
and the next action. Check `status` for `complete` or `incomplete`.

Record verified manual results with [`minibox check NAME --manual`](docs/remote.md#live-acceptance).
Replacing an app starts fresh manual checks. See the [onboarding roadmap](docs/journeys.md).

<details>
<summary><strong>Prepare a personal or dedicated Mac mini</strong></summary>

```sh
minibox setup guide
minibox setup power --only sleep --dry-run --json
minibox status
```

- **Personal** keeps your power preferences.
- **Dedicated** proposes disabling idle sleep on AC and restarting after power loss.
- **Before sign-in** adds an [experimental VM](docs/lima.md) for local apps after disk unlock.

On the host, `minibox setup power` previews both AC settings. Save the undo
commands. Apply only the reviewed scope with `--only sleep --apply`,
`--only autorestart --apply` or `--dedicated --apply`. This does not change
the saved checklist profile.

</details>

<details>
<summary><strong>Monitor apps, back up sources and test recovery</strong></summary>

Run `minibox check` to check a saved Mac using its setup profile
(personal by default). Use `minibox check NAME` for one app or
`minibox check --strict` for monitoring. Operational issues
return a nonzero exit code. Settings marked for review are advisory.

Run `minibox check --security` to review access and `minibox server schedule install`
to preview periodic checks. See [maintenance](docs/maintenance.md) for
heartbeat alerts, source backups and rollback.

Docker Desktop may need a login after a restart. Run `minibox server recovery`
and follow the [restart drill](docs/maintenance.md#recovery-after-a-restart)
to verify that your apps come back.

</details>

<details>
<summary><strong>Upgrading from homedeploy</strong></summary>

Install minibox on both ends of an SSH connection. Update scripts to use
`minibox`. Existing `homedeploy.yaml` files and `~/.homedeploy/` state are
used when their minibox equivalents are absent. Keep existing state in place.
See the [upgrade and rollback guide](docs/upgrade.md) for scripts and scheduled jobs.

</details>

---

<p align="center">
  <img src="docs/assets/mochi-sleep.gif" width="64" alt="Mochi sleeping">
  <img src="docs/assets/mochi.png" width="64" alt="Mochi peeking out of the Mac mini">
  <img src="docs/assets/mochi-maintenance.gif" width="64" alt="Mochi with a hard hat and wrench">
  <img src="docs/assets/mochi-success.gif" width="64" alt="Mochi celebrating a successful deployment">
  <br>
  <strong>Meet Mochi, the hamster behind minibox.</strong><br>
  Try <code>minibox hamster --once</code> in your terminal. No Docker required.
</p>
