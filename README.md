<p align="center">
  <img src="docs/assets/mochi.png" width="160" alt="Mochi the hamster peeking out of a Mac mini">
</p>

<h1 align="center">minibox</h1>
<p align="center">
  <strong>Your own little cloud.</strong><br>
  Ask your agent to host an app on your Mac mini. Watch it happen in your browser.
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#dashboard">Dashboard</a> ·
  <a href="#terminal">Terminal</a> ·
  <a href="docs/hosting.md">Hosting</a> ·
  <a href="SECURITY.md">Security</a>
</p>

Minibox runs static sites and self-contained Docker apps on a Mac you control.
The agent uses a CLI to inspect the Mac, preview changes and deploy. You see
what's running, which routes Minibox found and what changed. New apps bind to loopback
by default.

## Quickstart

On the Mac you want to host on, give an agent with terminal access this request.

> Set up https://github.com/kasperjunge/minibox on this Mac.
> Read `skills/minibox/SKILL.md` and open the private dashboard for me.
> Show me what’s already running and preview a local Focus timer.
> Ask before installing anything, changing settings or deploying.
> Keep existing apps intact. Once I approve, open the timer, verify it
> and show me how to stop it.

You can also point the agent at a trusted checkout. No installed skill is
required. The agent checks for [uv](https://docs.astral.sh/uv/) and
[Docker Desktop](https://www.docker.com/products/docker-desktop/) and guides
you through any sign-in.

1. **Look around.** The agent opens a read-only dashboard. Check that the
   target is **This Mac**. Expand **Setup checklist** to see what's ready.
   Your agent reports other Docker containers separately.
2. **Review the plan in chat.** Check the app name, source, memory limit
   and local access. Approve the timer or ask the agent to stop here.
3. **Try the app.** Open the timer under **Apps** and start a session. Check
   **Activity** for the deployment. Ask to preview stopping it when you're done.

Already running services? Try “Use Minibox to review this Mac and show me the
dashboard. Don't change anything.” For a laptop, start with
[connecting to a separate Mac](docs/remote.md).

## Dashboard

Run `minibox --local ui` on the host to reopen the dashboard. Keep its URL
private. **Refresh** updates the sample. Select an app to inspect health,
resource limits and observed routes. Copy a request to your agent to review
the next step or preview stopping an app. Pasting a request into chat
is a separate step. The dashboard never executes it.

The checklist shows current checks against saved preferences or defaults.
Drafts and approvals stay in chat. Agent labels are self-reported and
activity is best effort. Closing the tab leaves apps running. Ctrl+C stops
the temporary dashboard in its terminal.

See the [dashboard guide](docs/dashboard.md) for log summaries, activity,
the terminal dashboard and optional sign-in hosting.

## What fits the alpha

| Area | Scope |
| --- | --- |
| Start here | A local static site, the Focus timer, a read-only dashboard and the [agent walkthrough](skills/minibox/references/first-run.md) |
| Docker images | Trusted HTTP apps that work without root, a writable filesystem or outbound calls. See [requirements](docs/hosting.md#deploy-an-image). |
| Beta | [Laptop deployments](docs/remote.md), [Compose monitoring](docs/setup.md#already-running-docker-compose), [Tailscale and Cloudflare](docs/hosting.md#choose-the-audience) |
| Experimental | [Restart recovery](docs/maintenance.md#recovery-after-a-restart) and [hosting before sign-in](docs/lima.md) |

A healthy container alone can't prove reachability. Existing proxies may
forward local ports. Test shared access from an allowed and a denied client.
Docker Desktop may need a login after reboot. See [security](SECURITY.md)
and [what has been verified](docs/server-plan.md).

## Terminal

For a first installation with Git, uv and Docker Desktop, run

```sh
git clone https://github.com/kasperjunge/minibox.git &&
  cd minibox && uv tool install --python 3.13 . &&
  minibox --local ui
```

In a second terminal outside the checkout, run `minibox --local status`.
If Docker is ready and the name `focus` is unused, create a new folder.

```sh
mkdir focus && cd focus &&
  minibox --local init --template focus &&
  minibox --local deploy --dry-run --json
```

Check the source, local access and memory budget. Keep `--local` throughout.
A [saved SSH default](docs/remote.md#deploy-from-the-laptop) can send files
to a different Mac even during a preview. If the plan looks right, run

```sh
minibox --local deploy &&
  minibox --local check focus &&
  minibox --local open focus
```

The preview port is provisional. Edit `public/index.html` and refresh the
timer. Preview removal with `minibox --local stop focus --dry-run --json`.
Run `minibox --local stop focus` to remove its containers and keep the files.

## Go further

- [Install the agent skill or choose a setup plan](docs/setup.md)
- [Try the TensorBoard example](examples/tensorboard)
- [Monitor, back up and restore apps](docs/maintenance.md)
- [Upgrade from homedeploy](docs/upgrade.md)
- [Read the alpha release notes](CHANGELOG.md)
- [Contribute](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md)

The [MIT license](LICENSE) covers the code, docs, agent skill and Mochi artwork.
