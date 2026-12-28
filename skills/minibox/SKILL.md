---
name: minibox
description: Set up Minibox from a repository link, connect a laptop to a Mac mini, inventory running services, discover routes, host a project on a Mac mini, plan or resume Mac server setup from a Minibox checklist, migrate existing Docker Compose services, manage local or SSH deployments, or diagnose Minibox Docker, Tailscale, Cloudflare and DNS issues. Use for requests like "connect my MacBook to my mini" or "host this on my Mac mini".
---

# Minibox

For “set this up” or a first visit from a repository link, follow
[first run](references/first-run.md) even if Minibox isn't installed.
Open the private dashboard for the user, explain the plan in chat and
wait for approval before deploying. For a setup preview or audit, keep
the host unchanged.

For app operations work from the app directory. Prefer the installed `minibox` CLI and put
`--json` after the subcommand. Use command-specific `--help` for version differences.
Use `--dry-run` for previews. JSON alone can change state. For URL and SSH
lookups use `open NAME --dry-run --json` and `connect ALIAS --dry-run --json`.
Exit 2 indicates a usage error. On exit 1 inspect the error or check report.
Keep diagnostics read-only unless the user also wants a fix.

Prefix Minibox commands you run with `MINIBOX_ACTOR=agent` so recorded
actions are labeled in the host dashboard. The marker travels over
Minibox SSH. It grants no permissions. Use `minibox ui --json` to read
recent activity. Monitor times show when checks ran.

## Identify the host

- For client setup, pairing or remote Docker failures, follow
  [Connect a laptop](references/client.md). Do the setup for the user.
  A laptop only needs Minibox and SSH to manage an existing host.
- Read `minibox server list --json` first. The dashboard and commands with
  `--server` honor the saved default. Pin the intended Mac for changes with
  `--server ALIAS` or put `--local` before the command for this computer.
  Keep the same explicit target through preview, execution and verification.
- Install from a trusted checkout with `uv tool install --python 3.13 .`.
  The hosting Mac needs Docker Desktop for ordinary deployments.

## Prepare a server when requested

For guided onboarding, plan imports or resuming setup, follow
[the setup workflow](references/setup.md). Inspect the saved checklist with
`minibox setup --dry-run --json` first. Work through authorized tasks,
recheck outcomes and leave explicit handoffs for manual tests. Use
`minibox setup guide` when the user wants to answer in their own terminal.

For a local walkthrough, open `minibox --local ui` and point to Setup checklist.
It follows the host’s checklist without saving progress. Ask the user to
verify manual steps before recording them.

Check `minibox setup --help` for the power action. If the installed CLI lacks
it and this skill lives in a trusted Minibox checkout, use
`uv run --project REPO_ROOT minibox` in place of `minibox` on that machine.
For SSH, verify the host CLI supports the same workflow before proceeding.

Docker Desktop may need sign-in after a reboot. Offer `--before-login` only
for experimental loopback hosting with Lima. Explain VM home-directory read
access, system startup changes and possible FileVault unlock first. Use
`minibox headless` commands for those apps. Existing deployments stay on their
original runtime.

## First use and daily checks

On the hosting Mac, `minibox --json` shows container status and a suggested
`next` action. Treat it as guidance. Use `minibox check` for local health
and `minibox status` for URLs. Running containers do not prove reachability.

For a requested remote dashboard, run `minibox ui --server ALIAS` on the
client. Keep the temporary URL private. Verify with `--json` for a single
sample. A server loopback address belongs to the host. For native local
apps use a separate SSH tunnel, and for Compose follow its existing route.

For persistent hosting, preview `minibox ui install --dry-run --json` on
the host. Only add `--share` for explicitly authorized tailnet access.
Use the same options with `--apply` after approval. Check `minibox ui status`.
Treat `minibox ui url` output as a secret. Verify shared access separately.
Preview removal with `minibox ui remove` before applying.

For a first demo follow [Try a local app](references/first-run.md#try-a-local-app).
Keep the dashboard visible through preview, verification and handoff.

## Give the dashboard a permanent home

During onboarding, offer **Minibox.app** on the Mac the user works from.
Use a stable installed CLI. Check `minibox app status --json`, then preview
`minibox app install --dry-run --json`. When authorized, run
`minibox app install --apply --json` and verify status. Leave unrelated
apps alone. Open Minibox from Spotlight or Finder and offer to show how
to pin it in the Dock. Never put a private URL in a shortcut.

The launcher follows the saved default at each launch. Check the target
first. On a paired laptop it serves a private local page over SSH. On the
host it reuses the running dashboard. Otherwise it starts a loopback
session that expires after five minutes without dashboard requests.
Plain `minibox ui` also reuses a matching session and can exit immediately.
Use `--local ui` for this Mac or `ui --server ALIAS` for a specific server.

Offer the optional sign-in service separately on the hosting Mac. Check
`minibox --local ui status --json` first. Preserve existing settings.
Preview `minibox --local ui install --dry-run --json` if absent, apply
when authorized and recheck status. The launcher needs neither a sign-in
service nor sharing. Removal via `minibox app remove` previews by default
and only affects the launcher.

## Find a missing Compose URL

During onboarding or when a link is missing, run `minibox inspect NAME --json`.
Use confirmed, unrestricted `routes` for opening the app. A host probe only
checks health. Check `route_warnings` before drawing conclusions.

- Read `route_review.candidates` and `route_review.suggested_service`.
  A suggestion means one registered app and one likely proxy in the project.
  Treat it as unverified.
  If several services or apps are possible, trace each relevant route.
  If no hint appears, check `server inventory --json` and `server routes --json`.
- Verify the hostname and handler against the live listener, proxy binding
  and upstream Compose service and port. Check path restrictions and auth.
  Avoid printing secrets or private paths. If ownership is unclear, leave
  the link unchanged and report the missing evidence.
- For an authorized fix, preserve the original project, web service and
  health path. Add `--route-service PROXY` to the host-side Compose command
  below, preview, then apply the verified mapping. Recheck `inspect` and test
  client access separately. An inventory or diagnosis stays read-only.
  Changing listeners, DNS or who can reach the app needs separate authorization.

## Migrate existing services

1. **Inventory the paired mini.** Start with `minibox server inventory --json`
   and `minibox server routes --json`. Use `minibox inspect NAME --json` for
   each relevant app. Group containers by Compose project and service.
   Report unregistered containers separately from unmatched routes. Never
   assume a listener is an app. Keep existing registrations and volumes.
   Distinguish management, container state, host health and observed exposure.
   Preserve multiple routes. Treat ambiguous origins and Cloudflare edge policy
   as unknown unless verified. Never construct or reveal private paths.
   For drift, compare with a trusted previous snapshot using
   `minibox server routes --against FILE --json`. Keep snapshots private.
   A request to inventory is read-only. Link only services the user authorizes.
2. **Trace each service.** Inspect selected metadata for image, user, ports,
   mounts and write modes, restart policy, resource limits and dependencies.
   Check the source Compose file, launcher, backups, reverse proxies, tunnels
   and scheduled jobs. Avoid dumping environment values, tokens or logs.
   A loopback binding can still sit behind an external route.
3. **Establish a baseline.** Check a documented read-only health endpoint
   on loopback. A 404 at `/` can be normal for a token-based app. Distinguish
   liveness from database, calendar or other integration readiness. Never
   create a booking or push a commit as a test without authorization.
4. **Check fit before deploying.** Native apps need the image constraints
   below. Writable SQLite, repository storage, named volumes, outbound API
   calls, fixed host ports and custom runtime settings can block conversion.
   A successful dry run alone cannot prove compatibility. Keep incompatible
   services online. Prefer an in-place Compose link for these workloads.
   Never trade persistence, authentication or isolation for a passing check.
5. **Link in place when appropriate.** On the host, preview with
   `minibox server compose NAME --project PROJECT --service SERVICE --health-path PATH --dry-run --json`.
   Project and service default to NAME. Use one running container with one
   loopback TCP binding and a non-secret GET path returning 2xx. Verify the
   endpoint and project, then replace `--dry-run` with `--apply`. This writes
   only a registration. Run `minibox status`, `minibox check NAME` and
   `minibox check --strict --require NAME`. Compare container identity, mounts
   and bindings. Check the scheduled sample too, since it may run a different
   installation. Compose retains updates, backups and lifecycle. Check
   for missing URLs as described above. To roll back, preview
   `minibox server compose NAME --remove`
   and add `--apply` to unlink. Skip the native cutover steps for linked apps.
6. **Stage and verify.** For a compatible app, use a unique local name, the
   deployment preview below and an isolated copy of any input. Compare
   content, access and restart behavior with the baseline. Never run two
   writers on live data or duplicate jobs, notifications or webhooks.
7. **Cut over and report.** Confirm the intended audience and downtime.
   Preserve the old configuration and a verified application-consistent
   backup. Switch one service at a time, verify from the intended client
   and check monitoring. On failure restore the previous route and service,
   accounting for intervening writes. Report what moved, what still runs
   under Compose, rollback steps and checks still outstanding.

## Prepare the app

Inspect `minibox.yaml` or the legacy `homedeploy.yaml` before initializing.
Keep the manifest flat. Check for an existing deployment with the same name,
especially over SSH where different source directories can replace one another.

- For static sites, use `minibox init NAME` in a fresh directory. Put only
  the reviewed build output in `public/`. Remote previews already transfer
  these files over SSH. Shared and remote sites use snapshots.
- For images, use `minibox init NAME --image IMAGE --port PORT`. Build
  `:local` tags on the host. The process must bind all container interfaces,
  serve HTTP 2xx or 3xx at `/`, and work as UID 10001 with a read-only root,
  temporary storage and no outbound network. Flag incompatibilities before deploying.
- For live data, set `data: true` and pass `--data PATH` for a read-only
  mount at `/data`. Remote paths must be absolute on the host. Review files,
  samples and logs for secrets or unintended content. Never mount a Docker socket.

## Choose access and deploy

Default to loopback. A laptop can reach a remote loopback app through
`minibox tunnel NAME --server ALIAS --open` while the tunnel runs.
Use a sharing flag only for an explicitly authorized audience and exact hostname
where applicable. Resolve missing sharing details before exposing the app.

| Access | Manifest and prerequisites | Deploy flag |
| --- | --- | --- |
| local | Omit sharing fields | None |
| private | Set an unused `https_port`. Check Tailscale grants and `tailscale serve status`. | `--share` |
| protected | Set `domain`, `team`, `audience`. Check the Cloudflare Access policy covers the entire hostname. | `--protect HOST` |
| public | Set `domain`. Review anonymous access, writes, abuse limits and data exposure. | `--publish HOST` |

Cloudflare routes need an authorized cloudflared login. Never overwrite DNS,
reset Tailscale Serve or bypass Access to resolve a conflict.

1. Run `minibox deploy --dry-run --json` with the intended manifest, target,
   data and applicable flag. Check the source, audience, destination and budget.
2. If a changed source, access mode, domain or HTTPS port requires stopping an
   app, establish authorization for downtime and a recovery path first.
   Preview again after stopping. Never stop an unrelated app to free a name.
3. Deploy with the reviewed arguments minus `--dry-run`. Use the returned URL.
   A preview port can change. If deployment fails, inspect the current state
   before retrying.

## Verify and troubleshoot

- For local and private apps, run `minibox check NAME --manual --json`. Check
  the actual URL from the intended client. Only record manual passes observed
  or confirmed by the user.
- For Cloudflare, inspect `verification` or repeat `minibox check NAME --json`
  from the client with the same target. Separate container status, public DNS,
  local DNS and HTTPS. If only local DNS fails, allow cached failures to expire
  and recheck without overrides. Avoid redeploying for cache delays.
- A public 2xx verifies that response from this computer. Check meaningful
  content and distinguish external access still untested. For protected apps
  verify both signed-out denial and authorized access. Report any unverified steps.
- For failures, inspect `minibox check --json`, `minibox logs NAME` and
  `minibox logs NAME --gateway`. Redact sensitive details. Check the app listener,
  image and resource limits before changing routes.
- To retire a requested app, preview `minibox stop NAME --dry-run --json`
  with the intended target. Check the server and projects. Keep the same target
  when stopping without `--dry-run` and verifying with `minibox list --json`.
  Cloudflare DNS and tunnel resources
  remain. Treat their deletion as a separate action.
