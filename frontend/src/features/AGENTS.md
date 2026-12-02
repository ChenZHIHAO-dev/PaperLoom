# Feature boundaries

- Each feature owns its API access, UI, state and CSS. Share stable primitives instead of a generic form engine with many feature switches.
- Use another feature's public interface rather than importing its private UI or state.
- Preserve bilingual, responsive and keyboard/touch behavior. Update the nearest shared `AGENTS.md` when a feature's responsibility changes.
