# Search API

- Own keyword queries and search filters. Keep semantic search independently replaceable while preserving keyword behavior.
- Validate inputs and distinguish an empty result from a source/API failure.
- Test identifiers, bilingual terms, filters and adversarial query strings when affected.

- Use the shared public topic-matching contract for embodied parent/child filters; keep text-search behavior unchanged.
- Search remains literal case-insensitive substring matching with AND across whitespace-separated query terms. It does not expand FlashAttention into attention, index private notes/full text, or infer method usage/citation relationships.
- Public scope is all acquired searchable fields or title/title_zh only. Return bounded pages and the complete matching total, plus actual matching fields and a bounded verbatim excerpt; snippets are source text rather than generated explanations.
