# Discovery UI

- Own feed requests, topic/sort controls, source status and paper cards.
- Paginate matching records with explicit server offsets and totals. Topic/sort/interest changes return to page one; bookmark/note and background source refreshes preserve the page. Keep the source disclosure mounted during page navigation, ignore stale responses, and clamp pages after total changes.
- The current feed combines curated records with bounded official-source imports. Display actual import channels and task outcomes without implying trained personalization.
- Cover illustrations are application artwork. Use an original title when a localized title is missing, including accessible labels.
- Preserve responsive layout, bilingual labels and theme behavior. Refresh permission-dependent source controls after identity changes.
- Use `frontend-design`, `ui-ux-pro-max` and `playwright` for the design/inspection cycle described in `docs/en/development.md`.

- Keep source counters and refresh status compact on the default view. Full channels, warnings and seed/import breakdown belong in the accessible disclosure, without hiding failures after an update.
- The source disclosure opens a modal with source/scope/automation/activity panels. Drafts survive panel switches; active collection continues independently of dialog closure. Topic multiselect uses the existing server-side OR filter before pagination. Unsupported intersections, venue/year and quality filters use shared FeatureNotice without changing active filters. Label the existing recommended API ordering as Catalog order, not a quality ranking.
- Own the administrator ingestion-range form and resumable-job presentation. Keep frozen job ranges distinct from editable next-run settings, distinguish fetched/new/updated/unchanged/filtered records, and never present a paused or degraded task as complete.
- Use the public source refresh/resume API; show permission, validation, cooldown and failure states. Clear pending UI and stale responses when identity changes. Keep source configuration and detailed progress inside the disclosure.

- Own the collection configuration form, job counters and resume action inside the source disclosure. Distinguish paused/degraded/interrupted work from completed coverage. Render disabled credential-dependent sources explicitly.
- Collection directions come from the public topic catalog. Keep preset directions separate from additional manual keywords, retain the frozen job's directions, and match interests against public multi-topic IDs.
- Show acquisition source separately from publication evidence; missing publication metadata must never imply rejection.
- Admin automation controls persist the server schedule separately from the manual scope draft. Make conversion to rolling incremental/no fixed dates explicit before saving; run-now uses the saved configuration and does not enable a disabled schedule. Poll persisted task state and clear private controls/stale responses on identity changes.
- Research direction presets cover all catalog topics and preserve source selection. Explain native query mapping, shared candidate budgets and finite proceedings snapshots without implying all-year completeness.
- Publication backfill operates in bounded batches independently of ordinary browsing. Display checked/linked/pending counts and retained failures; unknown and ambiguous results are not rejection decisions.
- Keep source and research-direction drafts editable while background jobs run; only job-start mutations are blocked by an active job. Every available source can be unchecked, including the last one; validate an empty source/direction scope at Start/Save rather than restoring defaults.
- Use one direction/date/budget form for all sources. Platform categories are derived by the backend and have no editable single-platform input. The public catalog has six computing and eight embodied directions; expand legacy aggregate selections for display without recreating an aggregate entry.
- The immediate schedule toggle uses only the saved enabled flag and bypasses draft validation. Saving interval/scope keeps that flag unchanged. Distinguish an enabled schedule from an active batch, preserve drafts across toggles, and explain that disabling stops future automatic batches while current work completes.
- Publication diagnostics separate record-level matched/no-match/incomplete/not-checked partitions from cumulative provider calls, failures and cooldowns. Translate safe error codes, retain unknown states, show blocked eligibility and keep archived job counters distinct from the current catalog size.
- Automatic publication verification has its own immediate switch and saved unresolved-record retry interval. Neither action changes paper collection settings; toggles bypass draft validation, interval saves retain the switch, polling preserves unsaved drafts, and manual batches still respect per-record retry times and provider cooldowns.
