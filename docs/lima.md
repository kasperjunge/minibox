# Experimental startup before desktop login

[Lima boot autostart](https://lima-vm.io/docs/usage/autostart/) runs a VM as
your Mac user through a system LaunchDaemon. FileVault can still require
someone to unlock the disk. See [restart recovery](maintenance.md#recovery-after-a-restart).

Use a test Mac with Lima supporting `--condition=boot`, the Docker CLI and
Compose. Review [Lima's home directory mounts](https://lima-vm.io/docs/examples/)
before creating the VM. Prefer a dedicated hosting account. Reserve the default
Lima instance name `minibox` for this workflow.

## Preview and deploy

Choose option 3 in `minibox server setup` or preview the same plan directly.

```sh
minibox server setup --before-login --dry-run --json
minibox server setup --before-login
```

If Lima is missing, [install it with Homebrew](https://formulae.brew.sh/formula/lima)
and retry. Review the VM download, administrator access for boot registration
and AC power changes before confirming. Rerun after partial failures. Use
`minibox headless setup` for details. The original `minibox lima` alias still works.

From a new directory under your home folder, try a disposable site.

```sh
minibox init trial
minibox headless deploy --dry-run --json
minibox headless deploy
minibox headless list
minibox headless monitor --require trial
```

The `headless` prefix selects a separate socket, deployment inventory and recovery
baseline. It leaves the Docker context and existing deployments alone. Use
local access only. Images, mounted directories and memory must be available
inside this VM. The regular login monitor covers the default runtime only.

## Live drill

1. Run `minibox headless recovery begin` while the test site is healthy.
2. Restart manually during a maintenance window. Unlock the disk if required.
3. Before desktop sign-in, run `minibox headless recovery check --server home --json`
   from a [configured laptop](remote.md). Repeat while services settle.

A pass requires a changed boot session, a registered and loaded boot service,
the same healthy projects and no detected GUI session for the hosting user.
It cannot prove that nobody signed in earlier. Offline tests simulate these
conditions. Live boot on an encrypted Mac remains unverified.

Run `minibox headless stop trial` on the Mac to remove the test app. Preview
`minibox headless setup disable` and add `--apply` to unregister startup. This
can stop the VM and interrupt its apps. The VM and its disk remain.
