export function Logo({ small = false }: { small?: boolean }) {
  return (
    <span className={`brand ${small ? "small" : ""}`}>
      <svg width="38" height="38" viewBox="0 0 64 64" aria-hidden="true">
        <rect x="1" y="1" width="62" height="62" rx="17" fill="currentColor" />
        <path d="M17 12h21l10 10v30H17z" fill="var(--surface, white)" />
        <path d="M38 12v11h10" fill="#a8a8a8" />
        <path
          d="M26 31l11-3 3 13-14-10zm0 0v12"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linejoin="round"
        />
        <circle cx="26" cy="31" r="3.3" fill="currentColor" />
        <circle cx="37" cy="28" r="3.3" fill="currentColor" />
        <circle cx="40" cy="41" r="3.3" fill="currentColor" />
        <path
          d="M24 47h11"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
      </svg>
      <span>PaperLoom</span>
    </span>
  );
}
