# From a buying decision to a working Mac mini

**Your own little cloud.** Tell Minibox what you want to host. It checks
what's already working, guides the remaining work and verifies the result.

## Entry points

| Starting point | First useful experience | Success looks like |
| --- | --- | --- |
| Considering a purchase | Select workloads, audience and uptime needs. Compare hardware, electricity, maintenance and current hosting costs. | Make a buy or keep decision with clear assumptions and unsupported workloads flagged. |
| Unboxing a Mac mini | Choose personal or dedicated use. Review power, disk unlock, sign-in, Docker and remote management. | Reach a first app from another device and understand recovery after power loss. |
| Already own a Mac | Try a starter app with existing power preferences and loopback access. | Open a working app before deciding whether to share it. |
| Already run a server | Inventory existing services read-only. Explain compatibility, conflicts and migration options. | Test one app alongside the original and retain a way back. |
| Have a project to publish | Work backwards from the intended audience and hostname. | Verify useful content from the intended client, including access denial where relevant. |
| Returning after months | Resume unfinished checks and identify changed settings or unhealthy services. | Resolve the next issue and verify recovery without repeating setup. |

## One checklist across the journey

Start with Mac owners. Let the website generate a portable plan containing
preferences only. Keep host observations, manual evidence and credentials off
the website. The CLI owns task IDs, dependencies and verification. The terminal
and agent should agree on progress even after a reboot or a new conversation.

The agent inspects before changing anything. It explains privileged changes and
undo steps, guides interactive logins and physical steps, and waits for evidence
from the right device. A running container alone cannot confirm public access.

## Delivery order

- [x] **1. Persistent checklist.** Recheck host and app health, remember the
  profile, resume per-deployment acceptance tests and expose the next task in JSON.
- [x] **2. Guided onboarding.** Ask about goals, generate relevant tasks for
  SSH, private sharing, domains and recovery, and import/export preferences.
- [x] **3. Agent-led setup.** Teach the skill to resume the plan, preview
  scoped changes, handle authorization, verify and hand back manual steps.
- [x] **4. Landing page.** Propose GitHub Pages at `minibox.kasperjunge.com`.
  Show Mochi, a real deployment, four starting points and self-guided or AI setup.
  Connect the planner to the CLI without requiring an account.
- [ ] **5. First deployment.** Guide a starter or existing project through
  preview, deployment and a meaningful check from the intended device.
- [ ] **6. Discovery.** Inventory unmanaged services, routes and compatibility
  without changing them or collecting secrets.
- [ ] **7. Adoption.** Propose a manifest, test in isolation and plan a
  reversible cutover with explicit downtime and cleanup decisions.
- [ ] **8. Buying guide.** Estimate capacity and ownership costs with editable
  inputs. Explain availability tradeoffs and when existing hosting fits better.
- [ ] **9. Continuous care.** Surface drift between sessions, reminders,
  recovery drills and optional menu bar status.

## Validation

Test missing dependencies, repeat runs, changes and interrupted workflows offline.
For live acceptance, walk a fresh Mac through setup, reconnect from a laptop,
verify the chosen audience and run a planned restart drill. Separately test an
existing server without disturbing unmanaged workloads. Track hands-on checks
in the [server roadmap](server-plan.md).

## Landing page

Open [index.html](index.html) directly for a local preview. The planner
generates YAML, commands and an agent prompt in the browser. No build or
account is required. The Gammeldansk example links to a separate live site.

Before publishing, push the CLI revision with setup preview support and the
updated skill so the installation instructions work. For GitHub Pages use
the main branch's docs folder. Verify the default Pages URL and downloads
before connecting a custom domain. Publishing and DNS are separate steps.
