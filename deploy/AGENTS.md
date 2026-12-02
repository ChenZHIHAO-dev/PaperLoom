# Deployment conventions

- Keep examples generic, using `papers.example.com` and loopback application ports. Personal infrastructure, credentials and production data stay outside tracked files.
- Inspect existing reverse proxies and listeners before changing a shared server. Isolate PaperLoom and preserve unrelated projects.
- Build and test before activation. Validate proxy configuration, then reload the shared proxy when required.
- Keep runtime data and secrets separate from application code. Reuse an HTTPS entry rather than exposing an unnecessary public application port.
- Maintain `docs/en/deployment.md` in place. Keep one purposeful rollback copy when changing a live shared configuration, not repeated backup reports.
- Shared `AGENTS.md` files belong in Git; they are not needed in runtime images or release bundles.
- Keep development Compose isolated from production data and expose development ports only on loopback. Preserve native development as an option.
- Validate the final production image, then deploy and deliver that same tag. Keep source commits, image IDs and deployed versions explicit.
- Current systemd deployments remain active until a tested container cutover is authorized; preserve the existing database and other services.
