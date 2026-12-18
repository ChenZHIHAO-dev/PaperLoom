# Sign-in UI

- Own session state and sign-in/registration UI. Use the server's registration availability, log in immediately after account creation and present closed or unavailable registration explicitly. Credentials are entered by users and never hardcoded or persisted in the browser. Confirm new passwords locally and preserve normal login for existing accounts.
- Distinguish rejected credentials, rate limits and network failure.
- Refresh or clear private data and permission-dependent controls after login/logout/account changes.
- Use `playwright` to verify the changed authentication flow, including the topmost dialog and identity transitions.
