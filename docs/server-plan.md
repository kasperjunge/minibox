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

- [ ] Monitor health, disk space and exposure. Add external heartbeat alerts.
- [ ] Review firewall, SSH, credentials, update timing and dedicated accounts.
- [ ] Support rollback, backup, restore and cleanup of managed resources.
- [ ] Investigate unattended startup while preserving disk encryption.
