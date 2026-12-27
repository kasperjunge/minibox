# Minibox web dashboard

A home screen for a Mac mini. Help owners answer three questions quickly.
Is the server healthy? Where are my apps? What needs attention?

Keep the CLI and agent skill responsible for operations. Share host observations,
health rules and setup tasks across interfaces. Keep the management UI private.
A public status page would be a separate product decision.

## Iterations

- [x] **1. Local dashboard.** Run `minibox ui` on demand. Open a browser on
  loopback, show resources, apps, safe links, health and reviews, and refresh
  automatically. Support empty, degraded, offline and stale states. Bundle
  the page and Mochi with Python. Stop with Ctrl+C.
- [x] **2. App details.** Explain limits, access, runtime ownership and failed
  checks. Evaluate opt-in, bounded, redacted logs before exposing any output.
- [x] **3. Remote dashboard.** Open `minibox ui --server home` on the laptop
  over trusted SSH. Distinguish client and server loopback addresses.
- [x] **4. Setup assistant.** Follow the existing checklist as the user or
  agent works. Show prerequisites, manual handoffs and verified progress.
- [x] **5. Persistent hosting.** Optional background service with private
  Tailscale access, explicit authorization, uninstall and recovery tests.
- [x] **6. Activity.** Record deployments, incidents, recovery and agent actions
  locally with bounded retention. Distinguish observed events from inference.
- [x] **7. Agent requests.** Show the last recorded agent action and let
  people copy a request for a review, first app or stop preview. Approvals
  stay in chat. The dashboard stays read-only.
- [ ] **8. Management, if needed.** Evaluate against daily use. Require
  authentication, scoped actions, previews and confirmation before writes.

## Acceptance

Test without Docker or external requests by default. Check the installed
wheel separately on a live Mac. Verify compact screens, failed refresh,
Compose links and shutdown. A passing local check does not establish public
reachability. Avoid shell access, secrets, file editors and a second app model.

## Iteration 1 verification

Offline tests cover session boundaries, read-only requests, CLI modes and
snapshot errors. A temporary wheel installation displayed three healthy apps
on a live Mac. Headless Chrome checked desktop and compact widths, with
simulated failure, recovery, empty and Docker-offline responses. The server
was stopped after testing. No deployment or sharing changes.

## Iteration 2 verification

The details view distinguishes a missing container or changed Compose binding
from a failed probe. Log summaries require both `--logs` and a request from
the app dialog. Only fixed categories, counts and HTTP status codes leave
the Python process. Raw text remains available via the CLI.

Offline tests cover failed probes, disabled logs, source selection, bounds
and error redaction. Headless Chrome exercised a temporary wheel at desktop
and phone widths against one native and two linked services.

## Iteration 3 verification

Offline tests cover SSH dispatch, loopback suppression, failure without local
fallback and remote log summaries. An isolated OpenSSH client connected to
a temporary SSH test server on loopback using the packaged CLI. A headless
browser showed the three live services, only the shared app link, a Compose
log summary and the stale state after a failed refresh. A two-Mac trial
remains outstanding.

## Iteration 4 verification

The checklist shares each dashboard sample with the CLI setup rules.
Offline tests cover blocked steps, reopened checks, changes in manual
evidence and unreadable evidence without writing progress. A temporary
wheel showed three live apps and ten setup checks in headless Chrome at
desktop and phone widths. Simulated completion and unavailable evidence
kept the panel open across refreshes. Remote setup remains untested on
a second Mac.

## Iteration 5 verification

Offline tests cover explicit sharing, private links, route conflicts,
partial installation, repair and removal. A temporary wheel ran under a
separate macOS LaunchAgent with an isolated home directory. The loopback
page kept its URL after a forced restart. Removal unloaded the test job.
Live tailnet access and an actual logout and sign-in remain untested.

## Iteration 6 verification

Host history retains up to 100 events. Monitor entries compare adjacent
scheduled checks. Agents opt into attribution with `MINIBOX_ACTOR=agent`.
Offline tests cover concurrent writes, retention, invalid entries, previews,
rollbacks, Compose links, SSH forwarding and repeated monitor failures.
Headless Chrome tested the installed wheel at desktop and phone widths
with three live apps and isolated synthetic history. No live incident
or remote deployment was triggered.

## Iteration 7 verification

Offline tests simulate a saved SSH default, browser launch, requests and
shared views. A clean wheel on a Mac ran a disposable local timer with Docker.
Headless Chrome checked desktop and phone layouts, the setup request, opening
and starting Focus, the stop preview request and the agent activity after
cleanup. No sign-in service, network sharing or second Mac was involved.
