# React / TypeScript / Vite

- Use `npm ci` and `npm run build`; keep TypeScript strict and commit the lockfile for dependency changes.
- Feature CSS and business state stay with the feature. Keep a working same-origin production build and a development API proxy.
- Never embed backend credentials or private API keys in Vite variables.
- Follow [the shared design baseline](../docs/en/design.md): translucent white/cool surfaces, restrained blue/purple accents, layered dark mode, and no green. This supersedes the earlier grayscale-only palette. Keep language/theme controls inside My; paper cards open technical reading first.
- Preserve Chinese/English, keyboard/touch access, semantic theme tokens, deep links and responsive layouts. Product labels include 收藏 and 我的.
- Use `frontend-design` or `ui-ux-pro-max` for design decisions and `playwright` for real-browser verification, following the task map in `docs/en/development.md`.

- Mobile navigation uses the shared App-level scroll policy for every route and nested reader/dialog. Downward scrolling collapses it; upward/top/route changes and keyboard navigation reveal it. Preserve focused controls and reduced-motion behavior.
