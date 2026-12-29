# Frontend design guidelines

[中文](../zh-CN/design.md) | [English](../en/design.md)

This document governs PaperLoom frontend design and subsequent AI changes. Pages support paper discovery, overview, reading and saved items; papers take priority in the first viewport. Maintain design decisions alongside the owning CSS. Actual implementation status belongs in [progress](progress.md).

## Layout and interaction

- Keep Discover, Papers, Conferences, AI chat and My space in desktop and mobile navigation. Settings live in My space. Gate private views on sign-in.
- Discover contains public posts, topics and sorting. Papers owns catalog search, filters and quick reading. Only admins manage sources. The desktop composer uses a single title and action row, a full-height editor and a collapsible sidebar. Use a bottom sheet on phones. Use ConfirmDialog for in-app exit and destructive actions with keyboard dismissal and focus restoration.
- Use 8px layout steps with 4px half steps for inline controls. Control, group and dialog radii are 8, 12 and 16px. Keep primary targets at least 44 × 44px. Separate title, body and supporting copy with type size and weight. Use styles.css tokens with explicit verbs for destructive actions. On mobile, My space shows only the active section’s search field.
- Discover uses two columns on phones, three from 640px, four from 1024px and five from 1536px. Use a figure or text cover, title, venue/year, tags and bookmark. Split the desktop reader and keep actions fixed in the full-screen mobile reader.
- In Papers, aligned CSS Grid displays two, three or four columns according to available width; one column is allowed at 370px and below. Covers share proportions and card structure. Long titles wrap; tags wrap or scroll rather than shrink. Required text never overflows or collides with artwork.
- Paper overview dialogs retain a visible top bar with a short title, close control and essential actions; section navigation remains reachable. The body scrolls inside the dialog. Enter reading has a distinct role from the overview.
- Conference entries open details containing available dates, venue, description and sources. Missing information has an explicit state; a source link does not stand in for a fetched description.
- Mobile navigation follows the shared application scroll policy: downward travel hides it; upward travel, top, route changes or keyboard input reveal it. Modal dialogs take focus priority over background navigation.

## Filters and personal analysis controls

Discover Filters is a real draft form for any/all topics, venue type/names, formal year bounds, citation threshold and Best Paper/Oral selections. Show applied conditions and full-catalog option/coverage counts with clear group semantics; missing metadata stays unknown. Reset changes the draft until Apply, Clear changes active results, and changing filters resets pagination. Preserve source-modal drafts and saved interests.

Source scope shows one Maximum candidates per run field for all selected sources, replacing separate page-size/page-count inputs. Retain the independent optional new-paper limit and clear field validation. Loading or resuming existing work preserves its frozen budget. An explicit new Start uses the draft budget; Save updates the saved schedule.

My shows a compact Paper analysis and tasks overview: daily request allowance, remaining allowance, distinct papers successfully analyzed today. Tasks, Model configuration and Usage open separate dialogs with visible headers and internally scrolling content. Tasks are separated into active, successful, failed and other terminal groups; successful and failed rows are not mixed. Display the signed-in owner's connection/allowance/automation only. A saved key is represented by configured state, never filled back into an input or stored in localStorage. Owner-scoped change events update only affected visible data and preserve unsaved form drafts; stale saves show a revision conflict. Saving settings does not toggle automation. Enabling automation and model actions have explicit, keyboard-accessible confirmation that states the target/request implications; generation/regeneration first uses a short-lived preview. Pending cancellation remains separate from a running call.

Task cards/tables show safe states, progress and retained previous results; token views separate reported values, unknown usage, reservations and request counts. Do not label token totals as monetary cost. On mobile, forms and tables fit or scroll within their own surface, actions remain reachable and nested dialogs preserve focus. Logout/account switching clears configuration drafts, secret input and owner-specific data.

## AI chat controls

AI chat is separate, with private history, an optional paper before first send, readable messages and a reachable composer. Desktop history matches the conversation height with independent vertical scrolling; long titles wrap/clamp without horizontal scrolling. Distinguish direct chat from actually acquired body/complete-abstract context; preparation is not an acquired body. Model settings still navigate to My. Rename sits beside the title, works during generation and retains conflict drafts. Default short names are deterministic without a naming model call.

The composer embeds one plus attachment button at lower left and one upward-arrow send button at lower right, each with a 44px target and accessible bilingual name. The plus opens one image/document picker; keep the attachment control neutral and send action accented. PNG/JPEG/WebP allow four images of 8 MiB each, including image-only sends. PDF, UTF-8 TXT/Markdown and DOCX allow four documents of 10 MiB/200,000 extracted characters each. Private document previews show plain extracted text, without OCR or visual-understanding claims. Separate uploading from submission: uploads make no model call; failures preserve question/images for explicit retry/removal. Draft and saved images use private authenticated previews and keyboard-accessible nested enlargement dialogs with fixed load errors. Owner changes abort uploads and clear files, private URLs, drafts and enlarged state without browser persistence.

Distinguish current context page images from each answer's actual input. Four-section readings use their own manifest and keep continuous prose. Coverage is collapsed by default, showing actual images/pages, omissions, failed pages and fixed reasons. Legacy null never claims visual input or inherits current preferences. Automatic figures add bounded whole-page pixels to complete text without claiming correct understanding of every figure. Automatically read paper figures defaults on and controls automatic pages; direct uploads are independent. Do not restore removed text-scope/AI disclaimers.

Questions and conversation titles remain plain text. Assistant answers render Markdown/GFM and dollar-delimited KaTeX: restrained heading levels, readable paragraph/list spacing, emphasis, quotations, local code/table/equation scrolling and a bounded reading width. Preserve source formatting when copying. Streamed partial syntax remains readable; resizing or lazy font/module loading keeps the latest answer pinned only while the user is already at the bottom. Rendering failure retains the original text. Never render source HTML, remote Markdown images or provider reasoning; actual images still use private attachments. Unknown-send retries retain original text/images/identity, without automatic resend or text-only downgrade. Cancel only before dispatch and confirm inactive deletion. Interface language does not rewrite history. The five-item mobile dock, long text, attachments, sources and composer fit narrow screens; image-dialog close/focus controls stay reachable. Web search and multi-paper retrieval still have no action controls.

## Color

Light mode uses a white canvas, clear text hierarchy and thin boundaries. Dark mode uses layered gray-black surfaces. Blue identifies actions, links and selection. Avoid a green primary palette, broad gradients, glows and heavy shadows. State also uses text, icons or shape.

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--bg` | `#ffffff` | `#0d1117` | Page canvas |
| `--surface` | `#ffffff` | `#161b22` | Panels and dialogs |
| `--surface-alt` | `#f6f8fa` | `#21262d` | Secondary surfaces |
| `--text` | `#1f2328` | `#e6edf3` | Primary text |
| `--muted` | `#59636e` | `#9da7b3` | Secondary text |
| `--line` | `#d1d9e0` | `#30363d` | Boundaries |
| `--accent` | `#0969da` | `#79b8ff` | Actions, links and focus |
| `--on-accent` | `#ffffff` | `#0d1117` | Text on accent buttons |

Declare tokens in `frontend/src/styles.css`; feature CSS consumes semantic tokens instead of inventing themes. Derive selected, hover and focus surfaces from these colors. Translucent surfaces retain a readable solid fallback. Check text, borders and disabled states in both themes.

## Chinese and English typography

Use the platform sans-serif stack, with `PingFang SC`, `Microsoft YaHei` and `Noto Sans CJK SC` for Chinese. Do not apply negative Chinese tracking or artificially stretch English. Body and inputs are at least 16px, reading line-height about 1.8; page titles 26px at weight 600; card titles 16px with 1.55 line-height; regular metadata at least 13px. Accommodate bilingual title lengths independently instead of shrinking the entire interface.

Use a 4/8px spacing rhythm, moderate rounding and whitespace grouping. Establish spacing and typography before adding borders; avoid repeated nested boxes. Retain readable line lengths and browser zoom.

Technical reading keeps four section headings and continuous natural paragraphs. Remove visible Claim 1/2 labels, per-claim cards and repeated separators. Put related-source expansion once at the end of a section; preserve paragraph mapping for legacy fragment references. Keep readable line lengths, original-language quotations and keyboard-accessible source links. Omit the material-scope notice, AI-generation disclaimer and repeated abstract/source buttons beneath sections. The Abstract & sources tab and body-source links remain available; actual scope and AI provenance stay in backend metadata, without implying strict scientific verification.

## Components, icons and content

Share stable buttons, dialogs, feedback and transport primitives; feature modules still own business forms and queries. Use Lucide icons, accessible icon-button names and touch targets of at least 44px. Saved state includes a graphic and readable state rather than color alone.

Cover artwork is an application illustration, distinct from source-paper figures. Actual figures, numbers and experimental claims need sources. Use short diagram labels and explain details in prose. Preserve original titles, English method names and correct capitalization.

Actions without backend support use the shared `FeatureNotice` and display “功能待完善 / Coming soon”. Do not fabricate success, analysis, recommendation scores or saved service configuration. Failures in implemented features retain their real errors and retry actions. Existing locale and theme preferences remain persistent.

## States and accessibility

- Loading, empty, error, success and disabled states have explicit copy. Prevent duplicate asynchronous submissions and retain input after failure. Loading preserves the main layout; empty lists offer useful filter adjustments.
- Modal dialogs have a title, visible close control, Escape dismissal and focus containment. Restore focus to the opener. Narrow layouts scroll; fixed bars do not obscure text or focused controls. Respect safe areas.
- All actions support keyboards and visible focus. Expose selected state semantically and explain disabled actions. Check body, button and tag contrast; errors never depend on red alone.
- Hover, press and dialog entry use brief feedback, following the existing 130/190ms rhythm. Respect `prefers-reduced-motion`; avoid continuous decorative animation.

## Design workflow

Read this document and the target module AGENTS.md, then relevant installed guidance such as `frontend-design` and `oil-ui`. Inspect representative pages in a real browser across mobile/desktop, Chinese/English and both themes. Ask an independent agent to inspect pages or screenshots and review a primary flow, hierarchy, crowding and overflow; fix observed issues. Record states that could not be inspected truthfully.

References for this iteration: [Awesome DESIGN.md](https://github.com/VoltAgent/awesome-design-md), its [GitHub design analysis](https://github.com/VoltAgent/awesome-design-md/blob/main/design-md/github/DESIGN.md) and [getdesign.md](https://getdesign.md/). Adopt clear hierarchy, precise controls and surface relationships; colors, layout and rules are specific to this paper application. This is a design-document reference, not a runtime installation. Upstream files were not copied verbatim. Check each asset/text license before reuse rather than assuming every analysis inherits the catalog license.

Chinese top-level answer paragraphs indent by two characters; headings, lists, quotes, tables and English do not. Short inline equations retain native KaTeX layout without a scrollbar or extra focus stop. Only equations wider than their container by over two pixels acquire local scrolling; font readiness and container changes remeasure overflow. Text/copy/persistence remain unchanged.

Chat context is a compact title row; remove its scope/source/legacy-image copy and upload-format help. Omit character counters and shortcut prose. Enter sends once and Shift+Enter inserts a newline; IME confirmation, held keys and modified shortcuts do not submit. An uncertain send requires an explicit retry-arrow action with the original identity. Attachments and a bounded auto-growing field stay inside the input border without overlapping the icon row; give freed composer height to answers and preserve aligned history height. The page title, model/allowance summary and actions share a compact wrapping toolbar; the history/conversation grid fills the remaining workspace height rather than reserving a separate status row. Source quotations use readable mathematical typesetting with local scrolling only when needed. The desktop visibility control belongs in the sidebar header. Collapsing leaves only a 56px restore rail, frees the remaining width and removes hidden navigation from focus order; preserve the existing mobile dock.

## Deadline planning controls

Four views separate CCF classification, cross-field research, device following and journals. Keep desktop filters compact and allow mobile wrapping. Editorial tags never replace official CCF fields. Follow uses a separate 44px star button with aria-pressed, outside the detail-opening button. Prioritize followed IDs before server pagination. Tables support horizontal comparison; narrow screens use cards or contained table scrolling. Five-stage indicators combine shape, text and state, preserving unknown dates and existing-abstract eligibility. Detail follow/calendar/close controls remain reachable; historical rounds may fold. Device following does not claim account synchronization, and all-day calendar markers do not claim an exact clock.

The timeline compares current-page source dates with an explicit twelve-month axis and Today (UTC) line. Exact meeting widths stay independent of 44px hit areas; nearby marks use lanes. Desktop offers cards/table/timeline and mobile uses cards. Near-term dates use day text and borders rather than large alert fills. Source coverage and filtered-result scopes remain distinct. Sharing and zone selection belong in advanced controls.

Conference headers contain only title, CCF version and a sync chip. Desktop controls use three rows for views/display, conditions/search and status/planning; narrow screens fold advanced conditions. The content measure supports 1600px with 310px minimum adaptive cards. Maintenance and static sorting explanations stay out of the list. Status badges use borderless muted fills, sources follow acronyms and place/dates share one line. Precise source/conversion lines stay adjacent, date-only clocks remain unknown, provenance is grouped by round and account/opening actions stay neutral.
