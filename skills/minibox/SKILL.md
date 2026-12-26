---
name: minibox
description: Use Minibox to host a project on a Mac mini, plan or resume Mac server setup from a Minibox checklist, manage local or SSH deployments, or diagnose Minibox Docker, Tailscale, Cloudflare and DNS issues. Use for requests like “host this on my Mac mini” or “why can't I reach my Minibox app?”
---

# Minibox

Work from the app directory. Prefer the installed `minibox` CLI and put
`--json` after the subcommand. Use command-specific `--help` for version differences.
Use `--dry-run` for previews. JSON alone can change state. For URL and SSH
lookups use `open NAME --dry-run --json` and `connect ALIAS --dry-run --json`.
Exit 2 indicates a usage error. On exit 1 inspect the error or check report.
Keep diagnostics read-only unless the user also wants a fix.

## Identify the host

- Without `--server`, commands act on this computer. Check the intended host
  with `minibox status --json`.
  Include `--server ALIAS` consistently for a saved remote Mac.
- For a new remote target, use the same Minibox revision on both ends and
  an existing trusted SSH alias with batch login. Register it with
  `minibox server add ALIAS SSH_ALIAS`. Verify host keys before trusting them.
- To install from a trusted Minibox checkout, run `uv tool install --python 3.13 .`
  at its root. The hosting Mac needs Docker Desktop for ordinary deployments.

## Prepare a server when requested

For guided onboarding, plan imports or resuming setup, follow
[the setup workflow](references/setup.md). Inspect the saved checklist with
`minibox setup --dry-run --json` first. Work through authorized tasks,
recheck outcomes and leave explicit handoffs for manual tests. Use
`minibox setup guide` when the user wants to answer in their own terminal.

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

For a requested first demo, use `minibox init --template focus` in a fresh
directory named `focus` after checking the name is unused. Follow the preview
and deployment steps below. Verify with `minibox check focus` and offer
`minibox open focus` on the Mac. Leave sharing and power changes optional.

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
- To retire a requested app, preview `minibox stop NAME --dry-run --json` on the
  host. Then stop without `--dry-run` and verify with `minibox list --json`. Cloudflare DNS and tunnel resources
  remain. Treat their deletion as a separate action.
