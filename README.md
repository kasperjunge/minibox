# 🏠 homedeploy

Host websites and apps on your Mac mini.

Docker Compose runs your apps. Tailscale Serve shares them with your tailnet.
Cloudflare Tunnel gives them a domain, with optional login through Cloudflare Access.

## Try it locally

Install [uv](https://docs.astral.sh/uv/) and start [Docker Desktop](https://www.docker.com/products/docker-desktop/).
From a checkout of this repo, run

```sh
uv tool install --python 3.13 .
homedeploy doctor
mkdir hello && cd hello
homedeploy init
homedeploy deploy
```

Open the printed URL. Edit `public/index.html` and refresh.
Only the Mac can reach the default loopback listener.

```sh
homedeploy list --stats
homedeploy logs hello
homedeploy stop hello
```

## Prepare a Mac mini

```sh
homedeploy server doctor
homedeploy server setup --dry-run --json
homedeploy server setup
homedeploy server status
```

Setup assumes a dedicated Mac. It asks before using sudo to disable idle system
sleep on AC and enable restart after a power failure. Save the printed undo
commands. Use `--personal` to leave power settings alone. JSON previews by
default. `--apply` approves all proposed changes and uses noninteractive sudo
with `--json`. Check `observed` for the resulting values, including partial failures.

Docker Desktop may need a sign-in after reboot. Review its startup preference
and FileVault manually. Status reports container state. Verify local URLs on
the Mac and shared routes from another device after restart.

## Manage from a laptop

[Set up SSH and run remote deployments](docs/remote.md) with an explicit
`--server` target. Use `homedeploy server test NAME` to track recovery checks.

## Maintain and recover

Run `homedeploy server monitor` for one health check and `homedeploy server audit`
for a read-only access review. See [maintenance](docs/maintenance.md) for
heartbeat alerts, source backups, rollback and staging cleanup.

## Share an app

Set `access` in `homedeploy.yaml`. Stop an existing deployment before changing its audience.

| Access | Who can reach it | Deploy with |
| --- | --- | --- |
| `local` | Processes on this Mac | `homedeploy deploy` |
| `private` | Allowed tailnet users | `homedeploy deploy --share` |
| `protected` | Your Cloudflare Access policy | `homedeploy deploy --protect app.example.com` |
| `public` | Anyone | `homedeploy deploy --publish app.example.com` |

Read [setup and safety](docs/hosting.md) before sharing.
See the [TensorBoard example](examples/tensorboard) for a Docker app.

Every command accepts `--json`. Use `homedeploy deploy --dry-run --json` to inspect a plan.
