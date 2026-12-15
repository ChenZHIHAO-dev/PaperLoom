# Frontend design guidelines

[中文](../zh-CN/design.md) | [English](../en/design.md)

This document governs PaperLoom frontend design and subsequent AI changes. Pages support paper discovery, overview, reading and saved items; papers take priority in the first viewport. Maintain design decisions alongside the owning CSS. Actual implementation status belongs in [progress](progress.md).

## Layout and interaction

- Desktop keeps a sidebar and search. Navigation is Discover, Saved, Conferences and My. My sits near the sidebar bottom; account, language and appearance controls belong in its settings area.
- Discover has a compact header containing title, scope and actions, without slogans, introductory paragraphs or decorative heroes. Sources & collection uses the same outlined action treatment as Filters and opens a dialog. Keep source, schedule and publication-verification controls compact; remove repeated static explanations while retaining field labels, validation errors, job state and dynamic cooldowns. Provider diagnostics are expandable. Closing does not cancel background jobs.
- Aligned CSS Grid displays two, three or four columns according to available width; one column is allowed at 370px and below. Covers share proportions and card structure. Long titles wrap; tags wrap or scroll rather than shrink. Required text never overflows or collides with artwork.
- Paper overview dialogs retain a visible top bar with a short title, close control and essential actions; section navigation remains reachable. The body scrolls inside the dialog. Enter reading has a distinct role from the overview.
- Conference entries open details containing available dates, venue, description and sources. Missing information has an explicit state; a source link does not stand in for a fetched description.
- Mobile navigation follows the shared application scroll policy: downward travel hides it; upward travel, top, route changes or keyboard input reveal it. Modal dialogs take focus priority over background navigation.

## Filters and personal analysis controls

Discover Filters is a real draft form for any/all topics, venue type/names, formal year bounds, citation threshold and Best Paper/Oral selections. Show applied conditions and full-catalog option/coverage counts with clear group semantics; missing metadata stays unknown. Reset changes the draft until Apply, Clear changes active results, and changing filters resets pagination. Preserve source-modal drafts and saved interests.

Source scope shows one Maximum candidates per run field for all selected sources, replacing separate page-size/page-count inputs. Retain the independent optional new-paper limit and clear field validation. Loading or resuming existing work preserves its frozen budget. An explicit new Start uses the draft budget; Save updates the saved schedule.

My shows a compact Paper analysis and tasks overview: daily request allowance, remaining allowance, distinct papers successfully analyzed today and one automatic-analysis toggle. Tasks, Model configuration and Usage open separate dialogs with visible headers and internally scrolling content. Tasks are separated into active, successful, failed and other terminal groups; successful and failed rows are not mixed. Display the signed-in owner's connection/allowance/automation only. A saved key is represented by configured state, never filled back into an input or stored in localStorage. Owner-scoped change events update only affected visible data and preserve unsaved form drafts; stale saves show a revision conflict. Saving settings does not toggle automation. Enabling automation and model actions have explicit, keyboard-accessible confirmation that states the target/request implications; generation/regeneration first uses a short-lived preview. Pending cancellation remains separate from a running call.

Task cards/tables show safe states, progress and retained previous results; token views separate reported values, unknown usage, reservations and request counts. Do not label token totals as monetary cost. On mobile, forms and tables fit or scroll within their own surface, actions remain reachable and nested dialogs preserve focus. Logout/account switching clears configuration drafts, secret input and owner-specific data.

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
