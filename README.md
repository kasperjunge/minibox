<p align="center">
  <img src="docs/assets/mochi.png" width="128" alt="Mochi peeking out of a Mac mini">
</p>

<h1 align="center">minibox</h1>
<p align="center"><strong>Your own little cloud.</strong></p>

Host websites and Docker apps on your Mac mini. Your agent handles setup
and deployment. You review changes in chat and see what’s running in a
private dashboard. New apps are local by default.

## Quickstart

On your Mac mini, paste this into a coding agent with terminal access.

```text
Set up https://github.com/kasperjunge/minibox on this Mac.
Open the dashboard and preview a local Focus timer.
Ask before installing or deploying. Keep my existing apps untouched.
```

Minibox uses Docker Desktop and uv. Your agent can help you get both ready.

## Dashboard

![Minibox showing three healthy apps, Mac resource usage and the latest agent deployment](docs/assets/dashboard.png)

After you approve the deployment, open the timer under **Apps**. Check **Activity** to see what your agent
changed. To reopen the [dashboard](docs/dashboard.md), run `minibox --local ui`.
For Spotlight and Dock access, [install Minibox.app](docs/dashboard.md#open-from-spotlight).

[Visit the Minibox website](https://kasperjunge.github.io/minibox/)

[Setup](docs/setup.md) · [Hosting](docs/hosting.md) · [Security](SECURITY.md) · [Alpha notes](CHANGELOG.md) · [MIT](LICENSE)
