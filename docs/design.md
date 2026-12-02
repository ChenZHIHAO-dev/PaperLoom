# Interface design

PaperLoom is a paper discovery and reading workspace. The interface prioritizes search, paper titles, source material and saved notes. Chinese labels are 发现、收藏、会期、我的; account and appearance settings stay inside My.

This is the single design baseline. The current white/cool-accent direction replaces the earlier grayscale-only pass. Green is not used. Colors, motion and components should be revised here and in their owning CSS together.

## Visual language

Use white space and faint cool borders for separation. Blue and restrained purple accents identify active actions and selected controls. Avoid large decorative gradients, saturated page backgrounds, heavy shadows, ambient animation and literary slogans. The GitHub reference informs hierarchy, precise controls and restrained color; PaperLoom keeps its own layouts, copy and assets.

The desktop keeps a fixed sidebar, wide search, topic filters and masonry paper cards. My remains the large lower-left entry. Mobile uses the same content with a bottom dock; the source-status disclosure is compact so papers start near the first fold. Full source channels and warnings remain available on demand.

## Semantic tokens

Values are declared in `frontend/src/styles.css`. Feature CSS consumes tokens instead of adding alternate page palettes.

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--bg` | `#ffffff` | `#151b26` | Page canvas |
| `--surface` | `#ffffff` | `#1d2533` | Panels, dialogs and sidebar |
| `--surface-alt` | `#f5f7fb` | `#252f40` | Quiet controls and secondary surfaces |
| `--text` | `#202633` | `#edf1f8` | Primary text |
| `--muted` | `#637083` | `#b1bbcc` | Secondary text |
| `--line` | `#e8ecf3` | `#303c50` | Borders and dividers |
| `--accent` | `#5264ce` | `#b0bcff` | Actions, focus and active navigation |
| `--on-accent` | `#ffffff` | `#192244` | Text on primary buttons |
| `--accent-bg` | `#eef1ff` | `#303d63` | Selected-control background |
| `--nav` | `#f0f3ff` | `#2a3656` | Selected desktop navigation |

`--header-bg` and `--dock-bg` provide translucent surfaces with backdrop blur; their solid base remains readable without blur. The dark theme uses separate surfaces and boundaries rather than one flat gray. Check contrast independently in both modes.

### Paper illustrations

Application illustrations use the `--art-blue-*`, `--art-purple-*`, `--art-cyan-*` and `--art-neutral-*` token pairs. They provide restrained topic cues and variation. Text labels still identify topics; color is not the sole signal. Low-saturation cyan stays on the blue side of the palette.

Card illustrations are original schematics, not source-paper figures or experimental plots. Keep the visible attribution. Real figures and measured results require a separate source-aware implementation; decorative diagrams must not imply fabricated measurements.

### Typography and spacing

Use the system sans-serif stack. Body reading, abstracts, notes and editable input are at least 1rem; card titles are at least 1rem, summaries 0.875rem and regular metadata 0.8125rem. Illustration microtype is part of the artwork and does not carry required information. Preserve browser zoom and a readable line measure.

Use the existing 4/8px rhythm, responsive gutters and 44px minimum touch targets. Align content rather than adding boxes around every group. Keep the default source status to a light row; expanding it is an explicit action. Do not introduce a large empty hero before the feed.

On mobile, the sorting control has a fixed 44px icon target with a native select, complete option labels and an accessible current value. Topic labels keep their full width inside the horizontal scroller; the sorting control has its own space.

## Logo and iconography

The mark combines a folded paper page, a computing chip with pins and a three-node neural connection. The paper/chip silhouette should remain recognizable at 24px; the node detail enriches larger sizes. Use the same geometry in the React `Logo`, `frontend/public/logo.svg` and `frontend/public/favicon.svg`. The mark uses blue with white content and a pale fold. Do not add different badges or alternative marks for individual screens.

UI icons use Lucide with consistent stroke weight and explicit accessible names on icon-only actions. Decorative icons beside text are hidden from the accessibility tree. A saved state includes both the filled bookmark and its label/state, not only a color change.

## Motion and navigation

`--motion-fast` is 130ms and `--motion-ui` is 190ms. Hover changes color, borders and a small shadow; press adds a 1px downward response. Paper covers do not float on hover. Dialog entry has one short opacity/6px transition. No continuous decorative motion is used.

### Global mobile dock

The shared `useAutoHideNavigation` hook belongs at App level and applies to Discover, Search, Saved, Conferences, My and nested vertical readers/dialogs. Scroll events are observed in document capture phase because nested element scroll events do not bubble.

- Track each vertical container independently and ignore horizontal-only scrollers.
- After downward travel of 18px below 80px, collapse the dock with a transform. Upward travel of 10px reveals it.
- At the first 16px, after route/paper changes, and during Tab navigation, show the dock.
- A visibly keyboard-focused dock control stays visible. Pointer focus from tapping a tab must not prevent the next touch scroll from collapsing it.
- Hidden navigation uses `inert`, `aria-hidden` and disabled pointer hit testing. Keep the page's bottom space reserved; collapsing must not reflow content.
- Apply the same direction detection to dialog scrolls. Dialog modality and focus trapping continue to take priority over the background dock.

Respect `prefers-reduced-motion`: state changes still occur, with transitions/animations disabled. Focus rings remain visible. Sticky headers, the dock and dialogs must not obscure the focused control; retain scroll padding and safe-area space.

## Review cycle

Use `frontend-design` for visual decisions, `ui-ux-pro-max` for relevant guidance, and `playwright` for the real-browser check. The focused guidance for this pass covered active-state feedback, reduced motion and focus not obscured. Palette choices follow this project baseline rather than a generic generated palette.

Build, then inspect desktop and small-phone layouts, both themes, English/Chinese, every page's dock behavior, a paper dialog's own scroll, focus/Tab, login, save and source refresh. Record actual checks in the release workflow. Keep API and content behavior separate from visual changes.

References: [GitHub](https://github.com/), [Apple color guidance](https://developer.apple.com/design/human-interface-guidelines/color), [MDN prefers-reduced-motion](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion).
