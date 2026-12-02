# Application composition

- App owns navigation, shell layout and explicit cross-feature interactions. Feature forms, requests and business state remain in their modules.
- Preserve deep links, browser history and focus behavior.
- Keep identity changes coordinated through public feature contracts so private state is cleared or reloaded correctly.

- Apply the shared auto-hide navigation hook at App level, not per-feature. Observe nested scroll containers as well as the document; do not tie behavior to Discover alone. Keep fixed navigation space reserved so collapsing does not reflow the page.
