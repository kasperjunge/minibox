# Run setup with the user

## Resume before proposing work

1. Confirm the hosting Mac with `minibox server list --json`. For this Mac,
   use `minibox --local setup --dry-run --json` and keep the global `--local`
   flag for subsequent host commands. For a saved Mac, start with
   `minibox setup --server ALIAS --dry-run --json`.
   Append `--server ALIAS` for the chosen remote Mac on every setup, server
   doctor, server recovery and manual check command. Check the returned server.
   `minibox setup power` is host-only. A laptop must never receive the Mac's
   power changes.
2. Read `profile`, `goals`, `reopened`, `tasks` and `review`. A successful exit
   can mean `incomplete`. Preserve existing preferences on resume. For a new
   setup, ask only about unresolved choices that affect the work. Personal
   keeps AC preferences. Dedicated adds power and Docker sign-in checks.
   SSH, tailnet access, custom domains and restart drills are independent.
3. For a requested plan change, preview `minibox setup --plan FILE --dry-run --json`.
   The file is local to the client. To supply YAML through stdin use `--plan -`.
   Include `profile` and all four booleans (`ssh`, `private`, `domain`, `recovery`).
   Merge requested edits with existing values before import, which replaces
   preferences. A user-supplied replacement plan takes precedence.
4. For a preview request, summarize the proposed checklist and stop. For setup,
   save agreed preferences by repeating the plan command without `--dry-run`.
   With no changes use `minibox setup --json`. Never treat saved goals
   as consent to change system settings, disrupt services or share an app.

## Work through the checklist

Start with `next`. Use task IDs and `requires` to select pending work within
the user's request. Skip done and blocked tasks. Investigate unknowns with
`minibox server doctor --json` or the task's specific check. Automatic refers
to verification only. Treat instructions as guidance, never as shell input.

- **Power.** On the host run `minibox setup power --only sleep --dry-run --json`
  for `power.sleep`, or substitute `autorestart` for `power.autorestart`.
  Explain the effect, before/after values and undo command. Confirm the
  specific change is authorized before replacing `--dry-run` with `--apply`.
  Power changes use noninteractive sudo. If needed, ask the host operator to
  authorize in their terminal. If the values change, reassess. Check
  `observed` and retain the undo command.
- **Docker.** When Docker Desktop is stopped, preview
  `minibox server recovery start-docker --json`. Add `--apply` only for an
  authorized start. For capacity, review app limits before proposing changes.
  Guide sign-in preferences through Docker Desktop settings.
- **SSH and sharing.** Guide the user through Remote Login restrictions,
  trusted host verification, Tailscale sign-in or Cloudflare zone authorization
  as needed. Keep credentials out of chat. Verify from the intended client.
  CLI presence and a login certificate alone cannot prove access.
- **Apps.** For a requested first deployment, follow the app preparation,
  preview and verification steps in SKILL.md. For existing unhealthy apps,
  inspect logs first. Keep unrelated workloads running.

After each change run `minibox setup --json` and compare the affected
task by ID. If unchanged, investigate the cause before retrying. When a step
requires another person, device or maintenance window, continue independent
authorized work. Avoid repeating a stalled task or changing the goals to hide it.

## Record evidence and hand back

For manual tasks read `app`, `project` and `step` from the task. Inspect
`minibox check NAME --manual --project PROJECT --json`. Only after observing or
receiving confirmation of the exact test, repeat with `--pass STEP`. If the
deployment has changed, discard the stale result and retest.

- Plan downtime before restarting Docker or macOS. For reboot, use
  `--begin-reboot` before the planned restart unless `reboot_pending` is
  already true. Check the app after restart before recording the pass.
- A display sleep test needs the display asleep. A public test needs an
  anonymous client outside the home network. Private access requires both
  allowed access and off-tailnet denial. Test protected access signed out
  and signed in separately.

Finish with progress, verified outcomes, changes and undo steps, remaining
reviews and one concrete next action. For a handoff, specify the device,
what to do and what result to report. Include the targeted resume command.
