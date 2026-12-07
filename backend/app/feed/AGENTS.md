# Feed strategy

- Own feed ordering and filtering. The current release uses topic/time ordering over curated and imported records.
- Keep personalized or model-based strategies replaceable behind the same public contract; label a strategy according to its actual behavior.
- Test filters and ordering with imported, curated and missing-field records when changed.

- Apply parent/child and multi-interest topic filters before list limits. Keep OR within selected interests and AND with an explicit topic.
- Paginate only after filters and stable ordering. Return the complete filtered total plus offset/limit/has_more/next_offset; an out-of-range offset returns an empty page, not a fabricated total. Keep curated row order and use an ID tie-break for equal latest dates.
