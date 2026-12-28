# Manage a Mac from a laptop

With the Minibox skill, ask "Connect this laptop to my Mac mini and make
it my default." For manual setup, start with `minibox server list` for saved
aliases. `minibox server discover` lists other Macs on your Tailscale account
without contacting them. Online status alone does not verify SSH or Minibox.

Install the same minibox revision on both machines. Start Docker Desktop on the Mac.
Choose a recognizable computer name in System Settings → General → About.
[Connect both devices to Tailscale](https://tailscale.com/docs/install/mac)
and check that tailnet grants allow SSH from the laptop.

1. In General → Sharing, enable [Remote Login](https://support.apple.com/guide/mac-help/mchlp1066/mac)
   for only the hosting account. This can also allow LAN access. Avoid router port forwarding.
   [Screen Sharing](https://support.apple.com/guide/mac-help/mh11848/mac) is optional.
2. Use an existing SSH key or create a new passphrase-protected Ed25519 key with
   `ssh-keygen -t ed25519`. Append only its public key to the account's authorized keys.
3. Configure an [SSH alias](https://man.openbsd.org/ssh_config) called `mini` with
   HostName set to the Mac's tailnet name, User and IdentityFile. Connect with
   `ssh mini`, verify the host fingerprint on the Mac before trusting it and load
   the key into your agent. Minibox requires a trusted host and batch login.

## Pair once

On the laptop, pair the trusted SSH alias. This checks Docker and Minibox,
then makes the mini the default for dashboards, deploy previews and deploys.

```sh
minibox server pair mini
minibox
minibox status
minibox connect
```

With a single saved alias, `minibox server pair` is enough. Pairing never
changes an existing destination to another Mac. Use `minibox --local status`
to check the laptop or `minibox server use --local` to clear the default.
Preview removal with `minibox stop NAME --dry-run --json`. Run `minibox stop NAME`
to remove the deployment on the paired mini. Use `minibox --local stop NAME`
for this computer. Update both CLIs for remote stops. Compose owns linked apps.

SSH sessions ignore the saved default. Run host-only commands such as
`server compose` after connecting. Type `exit` to return.

The shell uses the same trusted host and key as deployments with agent,
X11 and port forwarding disabled. Use `minibox connect --dry-run`
to inspect the destination without connecting. Add `--json` for scripts.

## Dashboard over SSH

Run `minibox ui` on your laptop. Use `--no-open` to print the
temporary local URL, or `--json` to fetch one report without starting a
web server. Press Ctrl+C to stop. No dashboard listener is added to the Mac.

Each refresh calls the remote CLI over SSH. With `--logs`, selecting a log
source requests a summary generated on the Mac. Raw logs stay there.
On connection failure the dashboard marks the last sample stale and retries.
Check `minibox ui --json` for terminal diagnostics.

The Mac's loopback URLs are omitted. Use the tunnel command in the details
of a local app. Linked Compose services keep their existing routes. Shared
links open from the laptop and still depend on its network and identity.

## Deploy from the laptop

From an app directory, preview and deploy to the same target.

```sh
minibox deploy --dry-run --json
minibox deploy
minibox status
minibox logs hello
minibox check hello --manual
```

Even a preview sends the validated manifest and static files over SSH. Static
sites snapshot `public/` (24 MiB, 2048 files). Redeploy to update. Image apps
use the Mac's Docker images or registry pulls. Build local tags on the Mac.
An absolute `--data` directory refers to the Mac. No data directory is uploaded.
Remote deployments with the same app name replace one another on that server.

Each remote deploy previews the same files before applying. Minibox checks
the saved SSH alias and Docker engine against that preview. If either changes,
check the destination and retry. Older versions can still preview. Update
both machines before deploying if engine verification is unavailable.

## Open a local app on your laptop

```sh
minibox tunnel hello --dry-run
minibox tunnel hello --open
```

The preview checks the remote inventory. The second command opens the app
after an HTTP check. Keep it running and press Ctrl+C to disconnect. Omit
`--open` to print the URL only. Use `--port 9090` for a fixed laptop port.
With `--json`, read the ready line and keep the process alive.

For a before-login deployment use `minibox headless tunnel hello`.
The SSH server must allow local forwarding. Other processes on your laptop
can reach the forwarded port. The app's access settings stay unchanged.

Shared apps keep their existing HTTPS routes. For private or domain access, follow
[hosting setup](hosting.md) on the Mac and use the same explicit sharing flags.

## Live acceptance

`check NAME --manual` checks container state and probes the local gateway for running
local and private apps. Follow its manual steps on the appropriate devices.
After each success, repeat the command with e.g. `--pass headless`.
For reboot, first use `--begin-reboot` and only use `--pass reboot` after
the Mac restarts. Use `--reset` to clear results. Progress belongs to the deployed version on
the Mac. The command never restarts Docker or macOS. Schedule those tests
when downtime is acceptable and someone can unlock the Mac.
