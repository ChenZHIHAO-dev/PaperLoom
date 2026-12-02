# Sign-in UI

- Own session state and sign-in UI. Registration remains visibly closed. Credentials are entered by users, never hardcoded.
- Distinguish rejected credentials, rate limits and network failure.
- Refresh or clear private data and permission-dependent controls after login/logout/account changes.
- Use `playwright` to verify the changed authentication flow, including the topmost dialog and identity transitions.
