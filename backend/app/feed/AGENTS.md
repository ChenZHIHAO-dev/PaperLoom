# Feed strategy

- Own feed ordering and filtering. The current release uses topic/time ordering over curated and imported records.
- Keep personalized or model-based strategies replaceable behind the same public contract; label a strategy according to its actual behavior.
- Test filters and ordering with imported, curated and missing-field records when changed.

- Apply parent/child and multi-interest topic filters before list limits. Keep OR within selected interests and AND with an explicit topic.
- Paginate only after filters and stable ordering. Return the complete filtered total plus offset/limit/has_more/next_offset; an out-of-range offset returns an empty page, not a fabricated total. Keep curated row order and use an ID tie-break for equal latest dates.
- Advanced filters use explicit any/all selected-topic semantics and intersect venue type/names, formal publication-year range, minimum recorded citations and recognition. Selected venues and recognitions each use OR within their group. Years come only from recorded source/verified publication years, never substitute a preprint's first-submission year. Keep missing citations distinct from zero and match Best Paper/Oral only from dedicated recorded fields, never paper titles, abstracts, tags or private notes.
- The public /feed/filters endpoint reports catalog-wide options and known/unknown metadata coverage without network requests, mutations or private data. Missing quality metadata yields honest empty results, not fabricated counts. Keep old request parameters compatible and validate new ranges/enums before applying filters.
