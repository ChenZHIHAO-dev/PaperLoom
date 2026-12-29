# Stable frontend primitives

- Share transport, public data contracts, logo/cover illustrations, dialog mechanics and simple loading/empty states.
- Keep workflow-specific forms and business state in their feature.
- Apply keyboard handling to the topmost dialog and preserve focus restoration.
- Modal focus traversal skips hidden panels. FeatureNoticeProvider owns one bilingual feedback dialog for planned actions; use useFeatureNotice instead of feature-specific alerts or fake requests.
- Dialog close controls must use type="button" so a preview nested in a form never implicitly submits that form.
- Maintain bilingual text, semantic colors and touch/keyboard access in shared primitives. Check callers when a public contract changes.

- The global navigation scroll hook is shared UI policy. It must support all routes and vertically scrolling dialogs, ignore horizontal-only scrollers, reveal on direction change/top/route navigation, and retain visible keyboard focus.
- Canonical logo assets and the React Logo component must use identical folded paper + neural AI monogram geometry and the shared blue accent. See docs/en/design.md.

- Source job contracts expose validated ingestion scope, cumulative counters and committed per-source checkpoints. Keep legacy fields compatible; acquisition counts are not automatically new-paper counts.
- Topic contracts may expose parent IDs, multi-topic matches and acquisition presets. PublicationInfo renders the public evidence status without inferring acceptance or rejection; its own stylesheet contains only presentation rules.
- Publication associations preserve acquisition, preprint year and separately evidenced publication year. Show verified/candidate states and bibliographic evidence links; do not portray ambiguous title matches as confirmed publication. Schedule/backfill types describe server-persisted administrator workflows.
- Publication labels use the evidenced kind: Conference or Journal with its concrete name. Unknown kinds use a generic publication label without guessing; retain evidence-status explanations independently of this label.
- Shared topic normalization expands the legacy aggregate embodied selection into eight stable leaf IDs, preserving on-device preferences and saved scope displays while omitting the retired aggregate entry everywhere.
- Pagination renders server-filtered totals and loaded item ranges with accessible previous/next and validated page jumps. Public list contracts may expose offset/limit/next-offset; optional search match fields contain source text, never trusted HTML or inferred method relationships.
- Publication details expose canonical acquisition sources and per-provider query outcomes with safe links, readable failure reasons and retry times. Several sources for one canonical paper do not increase the paper inventory count. Never expose private identity recovery archives.
- Ingestion contracts carry optional max_new_papers (null means unlimited), limited job states and deferred-candidate counts. Preserve legacy optional fields and distinguish candidate budgets from canonical new-paper limits.
- VisionImage/VisualManifest and VisionImages share authenticated asset previews, nested enlargement dialogs and actual page/omitted/failed coverage without business or model side effects. Keep page arrays one-based, sanitize asset/source URLs, preserve unknown/legacy image input and never claim that supplied pages cover every figure.
- Use ConfirmDialog for in-app decisions, including unsaved work. Preserve focus restoration and Escape cancellation. Never use native alert, confirm or prompt.
