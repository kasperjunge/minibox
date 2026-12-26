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
