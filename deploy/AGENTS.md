# Deployment conventions

- Keep examples generic, using `papers.example.com` and loopback application ports. Personal infrastructure, credentials and production data stay outside tracked files.
- Inspect existing reverse proxies and listeners before changing a shared server. Isolate PaperLoom and preserve unrelated projects.
- Build and test before activation. Validate proxy configuration, then reload the shared proxy when required.
- Keep runtime data and secrets separate from application code. Reuse an HTTPS entry rather than exposing an unnecessary public application port.
- Maintain `docs/en/deployment.md` in place. Keep one purposeful rollback copy when changing a live shared configuration, not repeated backup reports.
- Shared `AGENTS.md` files belong in Git; they are not needed in runtime images or release bundles.
- Keep development Compose isolated from production data and expose development ports only on loopback. Preserve native development as an option.
- Validate the final production image, then deploy and deliver that same tag. Keep source commits, image IDs and deployed versions explicit.
- Production is managed through Compose. Native source, environment, configuration, database and unit are retired into one root-only legacy archive; do not recreate loose legacy paths. Prefer the previous working image for routine rollback. Preserve production data and unrelated services. Archive delivery must verify checksums, use the existing named volume and leave private runtime configuration intact.
- Normal releases use verified GHCR images and Compose pull/up. Keep CI verification in ci-verify.sh isolated to its own temporary containers, with no production data or host port bindings; image archives are a bootstrap/recovery path.
- Keep manage.sh/manage_release.py as the host maintenance entry. Pull and verify before stopping app; atomically replace one checked SQLite backup outside its volume, persist one recoverable transaction and serialize releases. Rollback keeps the live database. Never automatically restore an older snapshot or silently delete protected/shared images. Update paired deployment docs and run deploy/tests before installing changed maintenance code.
- Retain current and previous stable local images after a verified release. Retention defaults to preview, must match the active container/current and rollback Compose configuration/release record, and preserves images referenced by any container. Use explicit verified tags without force or global prune; never remove volumes or registry history. Preserve image_retention metadata when updating release.json, including the known bootstrap identity.
