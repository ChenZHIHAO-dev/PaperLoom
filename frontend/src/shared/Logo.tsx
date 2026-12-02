export function Logo({ small = false }: { small?: boolean }) {
  return (
    <span className={`brand ${small ? "small" : ""}`}>
      <svg width="40" height="40" viewBox="0 0 64 64" aria-hidden="true">
        <rect x="1" y="1" width="62" height="62" rx="17" fill="#5264ce" />
        <path d="M17 10h20l11 11v33H17z" fill="#ffffff" />
        <path d="M37 10v12h11" fill="#d7ddff" />
        <g stroke="#5264ce" strokeWidth="2.5" strokeLinecap="round">
          <path d="M22 32h4m-4 8h4m20-8h4m-4 8h4M30 25v4m8-4v4m-8 18v4m8-4v4" />
          <rect x="25" y="28" width="21" height="20" rx="4" fill="#5264ce" />
        </g>
        <path
          d="m30 33 10 1-5 9z"
          fill="none"
          stroke="#ffffff"
          strokeWidth="1.7"
          strokeLinejoin="round"
        />
        <g fill="#ffffff">
          <circle cx="30" cy="33" r="2.3" />
          <circle cx="40" cy="34" r="2.3" />
          <circle cx="35" cy="43" r="2.3" />
        </g>
      </svg>
      <span>PaperLoom</span>
    </span>
  );
}
