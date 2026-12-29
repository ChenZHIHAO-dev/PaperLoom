# Bibliographic export

- Own authenticated BibTeX/RIS export. Keep identifiers, paper versions and known publication details tied to their sources.
- Preserve explicit handling for incomplete author lists. Unknown fields stay unknown; announcement dates must not become first-submission dates.
- Use `nature-ref-verifier` for field-level checks. Test escaping, source-specific records, missing fields and authorization when affected.
- Resolve requested alias IDs to canonical IDs and emit each paper once, including requests containing both an alias and its canonical ID.
- Export standalone card bibliography fields only while published. Never emit card text, draft notes or invented author names. Use the source bibliography for cards linked to catalog papers.
