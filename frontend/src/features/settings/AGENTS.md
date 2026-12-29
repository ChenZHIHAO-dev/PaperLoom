# Preferences UI

- Own authenticated account settings, locale, light/dark/system appearance and on-device interests. Keep public browsing independent of these controls.
- Distinguish local preferences from account data. Show only implemented controls.
- Keep appearance/language settings inside My and verify persistence across reloads.
- Use `ui-ux-pro-max` and `playwright` for theme, language, touch and keyboard checks.
- Migrate the retired aggregate embodied interest into its eight leaf IDs on initial load and hot refresh; preserve other interests and never render the retired catalog entry.
- Compose the personal analysis-management entry through the analysis feature's public AnalysisManager component. Model credentials, tasks and usage are server-backed and account-specific; keep them separate from device-only locale/theme/interests. Clear management state after identity changes and preserve the existing settings controls.
