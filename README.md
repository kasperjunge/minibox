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

```sh
minibox list --stats
minibox logs hello
minibox stop hello
```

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

Setup assumes a dedicated Mac. It asks before using sudo to disable idle system
sleep on AC and enable restart after a power failure. Save the printed undo
commands. Use `--personal` to leave power settings alone. JSON previews by
default. `--apply` approves all proposed changes and uses noninteractive sudo
with `--json`. Check `observed` for the resulting values, including partial failures.

Run `minibox server recovery` to check power recovery, FileVault, Remote Login
and Docker Desktop startup. Follow the [restart drill](docs/maintenance.md#recovery-after-a-restart)
to verify all managed apps together. Status reports container state. Verify local URLs on
the Mac and shared routes from another device after restart.

## Manage from a laptop

[Set up SSH and run remote deployments](docs/remote.md) with an explicit
`--server` target. Use `minibox server test NAME` to track recovery checks.

## Maintain and recover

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
