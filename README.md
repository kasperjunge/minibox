<p align="center">
  <img src="docs/assets/mochi.png" width="160" alt="Mochi the hamster peeking out of a Mac mini">
</p>

<h1 align="center">minibox</h1>
<p align="center"><strong>Your own little cloud.</strong></p>

Host websites and apps on your Mac mini with Docker Compose. Apps stay on
loopback by default. Share with your tailnet through Tailscale Serve or use
Cloudflare Tunnel for a domain with optional Cloudflare Access login.

## Check on your Mac

Run `minibox` for a snapshot of this Mac and its apps. Mochi sleeps when
there are no deployments.

```text
  ◖ ⚡ ◗     Mac16,10 · Apple M4
 ( • ᴥ • )   Uptime 2d 4h 18m
 ╰─ᵕ──ᵕ─╯    Docker ready · 2/2 running

 CPU     ██░░░░░░░░░░  17%
 Memory  ███████░░░░░  58%  16 GiB total
 Disk    ████░░░░░░░░  33%  153 GiB free

 App       Status    Access     Used / limit
 blog      running   local      48 / 256 MiB
 notes     running   private    92 / 512 MiB
```

Use `minibox --no-mascot` to hide Mochi, `minibox --json` for scripts,
or `minibox --help` for all commands.

Run `minibox top` for a live view. It refreshes every three seconds.
Use `--interval 5` to change the pace and Ctrl+C to exit. Piping the
output or adding `--json` returns one snapshot.

Run `minibox open blog` to open a running app in your default browser.
Use `minibox open blog --json` to get its URL without opening a browser.

For a tiny break, run `minibox hamster` to watch Mochi power the wheel.
Press Ctrl+C to stop or use `--once` for one loop. No Docker required.

## Try it locally

Install [uv](https://docs.astral.sh/uv/) and start [Docker Desktop](https://www.docker.com/products/docker-desktop/).
From a checkout of this repo, run

```sh
uv tool install --python 3.13 .
minibox doctor
mkdir hello && cd hello
minibox init
minibox deploy
```

Open the printed URL. Edit `public/index.html` and refresh.
Only the Mac can reach the default loopback listener.

For automatic local redeploys, preview with `minibox watch --dry-run --json`.
Run `minibox watch` to deploy once and redeploy after saves to the manifest
or a static site's `public/` tree. Image apps watch only the manifest.
Mounted data stays live. Watch never builds images or enables sharing.
Fix invalid edits and save again. Ctrl+C ends the watch loop.
Use `--json` for one JSON object per deployment or error.

```sh
minibox list --stats
minibox logs hello
minibox stop hello
```

## Start from a template

Run `minibox templates` to browse offline or `minibox templates focus` to
inspect one starter. In a fresh directory, try

```sh
minibox init --template focus
minibox deploy --dry-run --json
minibox deploy
```

Choose `focus` for a 25-minute timer with five-minute breaks, `links` for
bookmarks stored in your browser at that URL, or `static` for the default
page. Each starter uses loopback and lives in `public/index.html`.

## Upgrading from homedeploy

Install minibox on both ends of an SSH connection. Update scripts to use
`minibox`. Existing `homedeploy.yaml` files and `~/.homedeploy/` state are
used when their minibox equivalents are absent. Keep existing state in place.

## Prepare a Mac mini

```sh
minibox server doctor
minibox server setup --dry-run --json
minibox server setup
minibox server status
```

Choose how you use the Mac in `minibox server setup`.

- **Personal** keeps your power preferences.
- **Dedicated** proposes disabling idle sleep on AC and restarting after power loss.
- **Before sign-in** adds an experimental VM for local apps after disk unlock.

Use `--personal`, `--dedicated` or `--before-login` to skip the menu. Without
a choice, `--dry-run`, `--json` and `--apply` retain the dedicated power profile.
Preview first. `--apply` approves the selected plan. Save the printed undo commands.

Run `minibox server recovery` to check power recovery, FileVault, Remote Login
and Docker Desktop startup. Follow the [restart drill](docs/maintenance.md#recovery-after-a-restart)
to verify all managed apps together. Status reports container state. Verify local URLs on
the Mac and shared routes from another device after restart.

Preview `minibox server setup --before-login --dry-run` and read the
[before-login guide](docs/lima.md) for limitations and the live test.

## Manage from a laptop

[Set up SSH and run remote deployments](docs/remote.md) with an explicit
`--server` target. Use `minibox server test NAME` to track recovery checks.
Run `minibox ssh` to open a shell on your only saved Mac, or choose one
with `minibox ssh home`.
Run `minibox tunnel hello --server home --open` to use a loopback app from
your laptop until you press Ctrl+C.

## Maintain and recover

Run `minibox checkup` for app health, available resources and host settings.
Use `--personal` to keep power preferences out of the recommendations,
`--server home` for a saved Mac or `--json` for scripts. Checkup exits
nonzero on operational issues. Settings to review are advisory. Verify
shared access from another device and recovery after a real restart.

Run `minibox server monitor` for one health check and `minibox server audit`
for a read-only access review. Preview periodic checks with
`minibox server schedule install`. See [maintenance](docs/maintenance.md) for
heartbeat alerts, source backups, rollback and staging cleanup.

## Share an app

Set `access` in `minibox.yaml`. Stop an existing deployment before changing its audience.

| Access | Who can reach it | Deploy with |
| --- | --- | --- |
| `local` | Processes on this Mac | `minibox deploy` |
| `private` | Allowed tailnet users | `minibox deploy --share` |
| `protected` | Your Cloudflare Access policy | `minibox deploy --protect app.example.com` |
| `public` | Anyone | `minibox deploy --publish app.example.com` |

Read [setup and safety](docs/hosting.md) before sharing.
See the [TensorBoard example](examples/tensorboard) for a Docker app.

Every command accepts `--json`. Use `minibox deploy --dry-run --json` to inspect a plan.
