# Hosting guide

## Choose the audience

- **Public** fits static sites and deliberately public data. Review forms, uploads,
  webhooks and expensive operations for abuse, authentication and rate limits.
- **Protected** fits dashboards with trusted viewers. Treat every mounted file
  as visible to those viewers. Check text samples before sharing TensorBoard.
- **Private** fits tools for your tailnet. Check its grants. Other members may have access.
- **Local** is the default. Keep shells, notebooks, databases, Docker management
  and agents with credentials away from public routes. Local processes can reach loopback.

Use trusted images. Containers limit the impact of a failure and still share a kernel.
A tunnel cannot fix vulnerabilities in your app.

## Deploy an image

```sh
docker build -t notes:local .
homedeploy init notes --image notes:local --port 8080
homedeploy deploy --dry-run
homedeploy deploy
```

The app must listen on all container interfaces and return HTTP 2xx or 3xx
at `/`. Rebuild or pull before redeploying a changed tag. Prefer digests for
published images. Tags ending in `:local` are never pulled.

- Omit `image` for a static site. Only put publishable files in `public/`.
  Shared sites use a snapshot. Redeploy after editing.
- Set `data: true` and pass `--data PATH` for one live, read-only mount at `/data`.
  Keep secrets out of that directory.
- Defaults are `memory_mb: 128` (MiB) and `cpus: 0.5`. The app runs as UID 10001
  with a read-only root, a 32 MiB temporary directory and an internal network.
  Images requiring outbound APIs, writable volumes or root are unsupported.
- Each gateway adds a 64 MiB limit locally or 128 MiB for Cloudflare. The budget
  checks combined homedeploy limits against the Docker VM. Leave room for other
  containers and temporary overlap during updates.

## Tailscale Serve

Install and connect [Tailscale](https://tailscale.com/docs/features/tailscale-serve),
enable HTTPS and check `tailscale serve status`. Choose an unused HTTPS port.

```yaml
access: private
https_port: 9443
```

Run `homedeploy deploy --share`. Serve forwards to a loopback gateway.
Keep Funnel off this port. Avoid adding other proxies to managed ports.

## Cloudflare Tunnel

Use a domain on Cloudflare. Install `cloudflared` and run `cloudflared tunnel login`
for that zone. Use an unused hostname with HTTPS redirects enabled.

For login, first [create a self-hosted Access app](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)
covering the whole hostname. Allow only the intended identities. Bypass caching
for private data. Add these fields to the manifest, replacing the placeholders.

```yaml
access: protected
domain: app.example.com
team: your-team
audience: "<64-character Access application AUD tag>"
```

Run `homedeploy deploy --protect app.example.com`. The connector requires a
valid Access token. Test signed out, then as an allowed user.

For anonymous access, set `access: public`, keep `domain`, remove `team` and
`audience`, then run `homedeploy deploy --publish app.example.com`.

Each hostname gets a separate tunnel. Its connector sees only its own config
and credentials. DNS conflicts stop deployment without requesting an overwrite.

## Operations

- Start Docker Desktop at login. Docker restarts the services. The Mac must be awake.
- Run `homedeploy logs NAME --gateway` for routing errors. A running container
  does not verify external DNS or the login policy.
- A replacement must pass an HTTP check before the old app stops. A later
  gateway failure can leave the app offline. Fix it and deploy again.
- `homedeploy stop NAME` removes local services, snapshots and managed Serve routes.
  To retire a hostname, also delete its DNS record and tunnel in Cloudflare,
  then remove its credential folder under `~/.homedeploy/tunnels/`.
  Keep `~/.homedeploy/` private and preserve it while deployments exist.
