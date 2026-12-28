# Setup and existing services

## Install and try Minibox in Terminal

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
A [saved SSH default](remote.md#deploy-from-the-laptop) can send files
to a different Mac even during a preview. If the plan looks right, run

```sh
minibox --local deploy &&
  minibox --local check focus &&
  minibox --local open focus
```

The preview port is provisional. Edit `public/index.html` and refresh the
timer. Preview removal with `minibox --local stop focus --dry-run --json`.
Run `minibox --local stop focus` to remove its containers and keep the files.

## Install the skill for future sessions

The [Minibox skill](../skills/minibox/SKILL.md) guides an agent through server
setup, deployment and troubleshooting. To install it for Codex, run these
commands from the repository root and keep the checkout in place.

```sh
mkdir -p ~/.agents/skills
test ! -e ~/.agents/skills/minibox && ln -sh "$PWD/skills/minibox" ~/.agents/skills/minibox
```

To pair a laptop, ask "Use $minibox to connect this laptop to my Mac mini
and make it my default server." The agent checks Tailscale, SSH and Docker.
Once paired, run `minibox` for the remote dashboard or `minibox --local`
for this Mac. See [remote setup](remote.md) for manual steps.

On the hosting Mac, try “Use $minibox to resume setup on my Mac mini.
Check what already works, preview power changes and tell me which steps
need my help. Open the private dashboard. Keep my apps local.”

The agent uses the saved checklist, verifies changes and leaves manual
tests pending until someone confirms the result. To inspect a proposed plan
without saving it, run `minibox --local setup --plan plan.yaml --dry-run --json`.
On the host, `minibox --local setup power --only sleep --dry-run --json`
previews just idle sleep. Substitute `autorestart` for power recovery.

## See what the mini hosts

Pair once with `minibox server pair mini` using a [trusted SSH alias](remote.md).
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
minibox --local server compose notes --project tools --service notes --health-path /health --dry-run --json
```

Check the service identity and loopback binding before linking it.

```sh
minibox --local server compose notes --project tools --service notes --health-path /health --apply
minibox --local check notes
minibox --local logs notes
```

The service needs one running container with a single TCP port published
on IPv4 loopback. Choose a safe GET path returning 2xx without credentials.
The registration keeps the host health endpoint for probes. Compose retains
control. `external` in legacy JSON identifies a link. Use `managed_by`,
`exposure` and `routes` in status for observed access.
For a missing URL, check `minibox inspect notes --json`. Under `route_review`,
Minibox lists possible routes in the same project. Verify the proxy upstream
before accepting a suggestion. Candidates stay out of **Open app**.
If a separate proxy in the same project serves the app, add
`--route-service proxy` to both commands, using the proxy's service name.
This also works on an existing link. Minibox checks the proxy's loopback
binding for routes and keeps probing the original service for health.
Use Compose to update or stop the service.
`minibox --local server compose notes --remove --apply` only forgets the link.

## Keep the Mac running

Run `minibox --local setup guide` to choose personal or dedicated use, laptop
management over SSH, private sharing with Tailscale, custom domains with
Cloudflare and recovery tests. Sharing goals check prerequisites only.
Publishing still requires explicit authorization.

Export your answers, then preview the import on the destination Mac.

```sh
minibox --local setup guide --export plan.yaml
minibox --local setup --plan plan.yaml --dry-run --json
```

To replace the preferences on that Mac, repeat the import without `--dry-run`.

The flat plan holds `profile` plus four booleans named `ssh`, `private`,
`domain` and `recovery`. Import replaces preferences. Omitted sharing and SSH
goals default off and omitted recovery defaults on. With `--server ALIAS`,
plan files stay on the client and the host saves preferences and progress.
Exports exclude host details and test results. Choose a new filename.

Run `minibox --local setup` to see your checklist. It refreshes live checks and
saves progress on the host without changing system settings or deployments.

```sh
minibox --local setup --dedicated
minibox --local setup next
minibox --local setup --json
```

Without a plan or guide, the first run defaults to personal use. Choose `--dedicated` to include AC
power and Docker sign-in checks or `--personal` to switch back. For a saved Mac, use
`minibox setup --server ALIAS` instead. Instructions refer to the hosting Mac.

Each run rechecks prerequisites and shows what reopened since the previous
run. `minibox --local setup next` highlights
one task. JSON includes all tasks, dependencies, progress, advisory reviews
and the next action. Check `status` for `complete` or `incomplete`.

Record verified manual results with [`minibox check NAME --manual`](remote.md#live-acceptance).
Replacing an app starts fresh manual checks. See the [onboarding roadmap](journeys.md).

### Prepare a personal or dedicated Mac mini

```sh
minibox --local setup guide
minibox --local setup power --only sleep --dry-run --json
minibox --local status
```

- **Personal** keeps your power preferences.
- **Dedicated** proposes disabling idle sleep on AC and restarting after power loss.
- **Before sign-in** adds an [experimental VM](lima.md) for local apps after disk unlock.

On the host, `minibox --local setup power` previews both AC settings. Save the undo
commands. Apply only the reviewed scope with `--only sleep --apply`,
`--only autorestart --apply` or `--dedicated --apply`. This does not change
the saved checklist profile.
