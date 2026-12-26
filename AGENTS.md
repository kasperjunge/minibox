# minibox

**Minibox is an agent-first CLI with a human-friendly interface for hosting and managing apps on a Mac mini.**

- Use Python 3.13 and uv. Run `uv run pytest`, `uv run ruff check .` and
  `uv run ruff format --check .`. Keep tests offline by default.
- Keep YAML flat and strict. Access defaults to loopback. Keep host paths,
  credentials, DNS settings and identity data out of examples and tests.
- Use `minibox deploy --dry-run --json` before changing a deployment.
  Only use sharing flags for the audience and hostname the user authorized.
- Never reset Serve, overwrite DNS or mount a Docker socket.
- Keep docs short and in English. Distinguish offline checks from live verification.
