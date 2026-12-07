# React / TypeScript / Vite

- Use `npm ci` and `npm run build`; keep TypeScript strict and commit the lockfile for dependency changes.
- Feature CSS and business state stay with the feature. Keep a working same-origin production build and a development API proxy.
- Never embed backend credentials or private API keys in Vite variables.
- Read `../DESIGN.md` and follow [the shared design baseline](../docs/en/design.md): white/neutral-gray light surfaces, layered graphite dark mode, restrained blue actions and no green primary palette. Preserve natural Chinese glyph spacing. Keep language/theme controls inside My; paper cards open an overview first, and the unimplemented full reader uses shared FeatureNotice.
- Preserve Chinese/English, keyboard/touch access, semantic theme tokens, deep links and responsive layouts. Product labels include 收藏 and 我的.
- Use `frontend-design` or `ui-ux-pro-max` for design decisions and `playwright` for real-browser verification, following the task map in `docs/en/development.md`.

- Mobile navigation uses the shared App-level scroll policy for every route and nested reader/dialog. Downward scrolling collapses it; upward/top/route changes and keyboard navigation reveal it. Preserve focused controls and reduced-motion behavior.
