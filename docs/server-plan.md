# Mac server roadmap

Our goal is to prepare a Mac mini for hosting, deploy from a laptop and know what will recover
after a restart. Track implementation here. Live validation is a separate milestone.

## 1. Prepare and inspect the host

- [x] Share checks across server doctor, setup and status with JSON output.
- [x] Report AC sleep, power recovery, FileVault and Docker sign-in dependencies.
- [x] Offer a dedicated server profile and a personal Mac profile. Preview changes,
  confirm, verify and show how to undo each change. Keep login and encryption manual.
- [x] Show host resources, Docker capacity, deployments and optional sharing tools.
- [x] Test offline with missing tools, partial failures and repeat runs.
- [ ] On a test Mac, apply and undo power settings and verify recovery after reboot.

## 2. Manage from a laptop

- [x] Guide Tailscale, SSH keys, hostname and optional Screen Sharing setup.
- [x] Add named SSH targets, artifact transfer, deploy, logs and status.
- [x] Guide domain and Access setup and provide audience-specific checks.
- [ ] Verify private, signed-out and authorized access from real devices.
- [x] Add resumable manual checks for headless use, Docker restart and reboot.
- [x] Test SSH command handling and snapshot replacement offline.
- [ ] Run [the laptop workflow](remote.md) against a test Mac over SSH.

## 3. Maintain and recover

- [x] Monitor container health, disk and declared access. Send opt-in success heartbeats.
- [x] Review firewall, SSH, credentials, update timing and dedicated accounts.
- [x] Support source backup, restore, rollback and cleanup of interrupted staging projects.
- [x] Document [startup dependencies and recovery limits](maintenance.md).

## 4. Schedule monitoring and verify recovery

- [x] Preview, install, inspect and remove a user LaunchAgent with opt-in heartbeats.
- [x] Check that the boot session changed before accepting a new reboot result.
- [x] Test scheduling, heartbeat suppression and simulated reboot over SSH offline.
- [x] Validate the generated plist and preview on macOS.
- [x] Verify HTTP content after replacement and rollback on a disposable local site.
- [ ] Verify scheduled checks across login and missed-heartbeat alerts on a test Mac.

## 5. Diagnose recovery across a restart

- [x] Inspect power, disk unlock, user session and Docker Desktop dependencies.
- [x] Compare all managed deployments across boots locally or via SSH.
- [x] Preview and explicitly start stopped Docker Desktop after desktop login.
- [x] Test changed boot sessions, missing apps and Docker failures offline.
- [x] Inspect the live Mac and preview Docker startup without restarting it.
- [ ] Run the [restart drill](maintenance.md#recovery-after-a-restart) on an encrypted test Mac.
- [ ] Evaluate a boot-time runtime after disk unlock and before desktop sign-in.

## 6. Try an isolated boot-time runtime

- [x] Add an experimental [Lima workflow](lima.md) for loopback deployments.
- [x] Preview VM startup and reversible boot registration without switching Docker contexts.
- [x] Test runtime isolation, SSH forwarding and pre-login recovery checks offline.
- [x] Verify setup previews and missing-runtime behavior on macOS.
- [ ] Run the live drill on a Mac with Lima and FileVault, including registration removal.

## 7. Guide setup by how the Mac is used

- [x] Offer personal, dedicated and experimental before-login choices.
- [x] Preview dependencies, power and VM steps together. Keep existing apps in place.
- [x] Test missing tools, declined plans and resuming partial setup offline.
- [ ] Verify first-time setup and recovery on a dedicated test Mac.

## 8. Use a Mac's loopback apps from a laptop

- [x] Forward a running local app through temporary SSH for both runtimes.
- [x] Check the HTTP response before opening a browser. Keep shared routes unchanged.
- [x] Test rejection, cleanup and interruption offline.
- [x] Verify OpenSSH forwarding and HTTP against an isolated loopback SSH server.
- [ ] Verify a laptop-to-Mac connection during the before-login drill.

## 9. Try the installed CLI on a Mac

- [x] Install a clean build in isolation and review setup without applying changes.
- [x] Deploy a disposable loopback site, inspect logs and stats, and verify HTTP.
- [x] Exercise invalid configuration, backup, restore, rollback and cleanup.
- [x] Mark new local preview URLs as provisional. Test both save methods with live Docker.
- [ ] Investigate brief partial responses immediately after local file edits.
