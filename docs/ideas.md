# 🐹 minibox ideas

Early ideas · 2026-12-26. See the [current roadmap](journeys.md).

## 1. Meet Mochi

<img src="assets/mochi.png" width="192" alt="Mochi, a golden hamster with a cream lightning bolt, peeking out of a silver Mac mini">

- [x] Draw [Mochi’s first portrait](assets/mochi.png) as a transparent PNG.
- [x] Check the portrait at 32 and 96 pixels on light and dark backgrounds.
- [x] Add the chosen portrait to the README.
- [x] Animate Mochi asleep when no apps are deployed.
- [x] Animate Mochi running on a wheel during deployment.
- [x] Animate Mochi celebrating a successful deployment.
- [x] Give Mochi a hard hat and a moving wrench for maintenance.

| Idle | Deploying | Success | Maintenance |
| :--: | :--: | :--: | :--: |
| <img src="assets/mochi-sleep.gif" width="128" alt="Mochi napping"> | <img src="assets/mochi-deploy.gif" width="128" alt="Mochi running on a wheel"> | <img src="assets/mochi-success.gif" width="128" alt="Mochi jumping through confetti"> | <img src="assets/mochi-maintenance.gif" width="128" alt="Mochi turning a wrench"> |

Keep terminal artwork optional. Keep JSON output free of decoration.

## 2. Terminal dashboard and shortcuts

- [x] Show host model, uptime, CPU, memory, disk and app status, access and memory when running `minibox` without arguments.
- [x] `minibox open NAME` opens an app in the browser.
- [x] `minibox top` shows live resource use.
- [x] `minibox watch` redeploys locally on manifest and static site changes.
- [x] `minibox ssh` connects to a configured Mac.
- [x] `minibox templates` browses starter apps. Create one with `minibox init --template NAME`.
- [x] `minibox checkup` summarizes existing health checks.
- [x] `minibox hamster` plays a tiny wheel animation.

## 3. Agent skill

- [ ] Teach Codex and Claude Code to configure an app, preview with
  `minibox deploy --dry-run --json`, deploy with authorized access and
  report offline checks separately from live verification.

## 4. Landing page

- [ ] Pair “Your own little cloud” with Mochi powering floating websites.
- [ ] Show `minibox init` and `minibox deploy` in a quick start.
- [ ] Try “Your hardware. Your apps. Your rules.” as closing copy.

## 5. macOS menu bar

- [ ] Show apps, resource use, logs and deployment health.
- [ ] Animate Mochi while a deployment runs.
