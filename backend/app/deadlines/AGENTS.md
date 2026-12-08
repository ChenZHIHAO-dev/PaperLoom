# Conference dates

- Own checked conference events and their official sources. Keep submission tracks, abstract/full deadlines, conference dates and notification dates distinct.
- Preserve the source timezone and reported precision. Unknown dates or times stay unconfirmed; do not infer next-year dates or invent a clock time.
- Recheck official pages when updating the snapshot and test timezone conversion and deadline status.
- `directory.json` owns versioned CCF classifications; `catalog.json` owns checked official editions. Community annual dates never overwrite current CCF ranks or silently become official verification.
- Daily refresh runs outside requests, with registered URLs, bounded responses/timeouts and a persistent atomic cache beside the database. Preserve previous good data, attempts/successes separately, source attribution and restart recovery. Tests disable live background refresh and inject source responses.
- Filter and sort before pagination. Related papers require publication-venue evidence and conservative identity matching; do not use a paper's title/abstract mention as a venue association. Distinct conferences/journals with the same acronym must stay separate.
- Use `nature-ref-verifier` for source/metadata verification principles; meeting dates still require the conference's own published evidence. See the skill workflow in `docs/en/development.md`.
