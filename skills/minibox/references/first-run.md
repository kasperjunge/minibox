# Set up Minibox from a repository link

Use this for “set it up” on the hosting Mac. Do the work yourself and keep
the user in control through the dashboard and your conversation. For a
laptop managing a different Mac, use [client setup](client.md) instead.
For an audit or preview, stay read-only and skip installation and the demo.

## Get ready

1. Establish which Mac will host the app. Check for an existing Minibox
   installation, uv, Docker Desktop and a local Docker context. Keep the
   user's context, existing services, settings and saved SSH default intact.
2. Use a trusted checkout of the repository the user supplied. If needed,
   clone it into a new directory. Read its skill and check which commands
   the installed version supports. For a first install, explain the user-level
   change and run `uv tool install --python 3.13 .` from the repository root
   when authorized. Check `minibox --help`. If needed, use the executable in
   `uv tool dir --bin`. Never force an upgrade or replace a skill link.
   Guide missing [uv](https://docs.astral.sh/uv/) or [Docker Desktop](https://www.docker.com/products/docker-desktop/)
   setup, including any sign-in the user needs to do.
3. Set `MINIBOX_ACTOR=agent` for every Minibox invocation. Read
   `minibox server list --json`, then `minibox --local setup --dry-run --json`
   and `minibox --local status --json`. Check for Docker errors and incomplete
   tasks. Keep `--local` throughout. Never send files to a saved server.
4. Run `minibox --local server inventory --json`. Count unregistered
   containers separately from managed apps. Review name conflicts, observed
   routes and discovery warnings. Summarize counts and unknowns in chat.
   Don't expose private names or links, or register or replace existing work.

## Show the user

Start `minibox --local ui` in a separate managed terminal on the user's Mac.
It can reopen an existing dashboard and exit. If it starts a temporary
read-only dashboard, leave the terminal running during setup. Never paste the link in chat. Point out **This Mac**, **Setup
checklist**, **Apps** and **Activity**. If the browser is unavailable, show
a brief summary from `minibox --local ui --json` and give the user the
command to open the dashboard themselves. Keep raw diagnostics private.

Explain what already works, what needs the user's attention and what you'd
change next. Show proposed preferences in chat. The checklist follows the
saved plan or defaults. Follow [setup](setup.md) for a requested plan or
existing host. Don't replace preferences, install a background service,
change power or enable sharing as part of a first app.

Offer the Spotlight launcher on the user's Mac and an optional sign-in
dashboard on the host. Follow [Give the dashboard a permanent home](../SKILL.md#give-the-dashboard-a-permanent-home).
Keep either installation separate from the demo.

## Try a local app

- For an existing host, review the apps first. For a new host, offer the
  Focus timer unless the user chose a project. Skip the demo if declined.
- Check that `focus` is unused and create a fresh, empty `focus` directory
  outside the checkout. If the folder or name exists, leave it alone.
  Choose an unused name with the user and substitute it throughout.
- In that folder run `minibox --local init --template focus --json`, then
  `minibox --local deploy --dry-run --json`. Check for a new static site on
  this Mac with local access, a provisional port and only the starter files.
  Show the source, audience, resource budget and how to stop it. Wait for
  approval of the preview. If anything changes, preview again.
- Run `minibox --local deploy --json`, then `minibox --local check focus --json`.
  Inspect `minibox --local inspect focus --json` for unexpected routes or
  incomplete discovery. Verify the returned loopback page shows the timer.
  Open it with `minibox --local open focus`. If you can't see the page,
  distinguish the HTTP check from visual confirmation.
- Refresh the dashboard. Show the app, its access and the recorded Agent
  event if available. Explain where to edit the page and what remains
  unverified. Offer to keep or stop the timer. To stop, preview
  `minibox --local stop focus --dry-run --json`, check the target, then run
  `minibox --local stop focus` only if requested. Verify it disappeared.
  Keep the source files. Ctrl+C stops only a temporary dashboard started in that terminal. Tell the user how to reopen it with `minibox --local ui`.
