# Workflow conventions

- Keep PR validation read-only. Package write permission belongs only to trusted main publication jobs.
- Pin actions to reviewed immutable commits. Checkout must support this repository's SHA-256 object format.
- Build and smoke-test the same production image that is pushed. Keep source revision labels and full commit tags traceable.
- Use the workflow GITHUB_TOKEN through password-stdin and temporary runner configuration. Never store personal tokens, production secrets or databases in source or image contexts.
- Do not use pull_request_target or automatically SSH into production. Server deployment remains a separate verified operation.
- Retain published commit tags rather than overwriting them. Serialize publication and preserve manual dispatch on main.
- Keep path filters aligned with app/build inputs; documentation-only commits need not publish an image.
