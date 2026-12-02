# Stable frontend primitives

- Share transport, public data contracts, logo/cover illustrations, dialog mechanics and simple loading/empty states.
- Keep workflow-specific forms and business state in their feature.
- Apply keyboard handling to the topmost dialog and preserve focus restoration.
- Maintain bilingual text, semantic colors and touch/keyboard access in shared primitives. Check callers when a public contract changes.

- The global navigation scroll hook is shared UI policy. It must support all routes and vertically scrolling dialogs, ignore horizontal-only scrollers, reveal on direction change/top/route navigation, and retain visible keyboard focus.
- Canonical logo assets and the React Logo component must use identical folded paper + neural AI monogram geometry and the shared blue accent. See docs/en/design.md.
