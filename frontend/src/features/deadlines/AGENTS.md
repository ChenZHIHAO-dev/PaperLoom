# Conference UI

- Own conference requests and display. Show official dates, original timezones, submission tracks, precision and sources; keep unknown/TBA states explicit.
- Distinguish abstract/full deadlines, notifications and conference dates. Preserve eligibility notes when an abstract deadline has passed.
- Do not synthesize future deadlines, CCF classifications or automatic synchronization status.
- Cards open a modal with a persistent close/header and independently scrolling detail. CCF field/rank, kind/status/name filters and pagination use server totals. Related papers render actual indexed publication matches and open the public paper flow.
- Keep official checks distinct from community refresh times. Show all reported milestones, original time precision and expired submission state; a suggested account date is advisory. Journal entries do not imply a common annual deadline. Refresh clock-based state while open; retain last results and show failures on polling errors.
- Use `ui-ux-pro-max` for layout, `nature-ref-verifier` for verification principles and `playwright` for real-date/empty-field display checks.
