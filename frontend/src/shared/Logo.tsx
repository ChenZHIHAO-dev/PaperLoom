export function Logo({ small = false }: { small?: boolean }) {
  return (
    <span className={`brand ${small ? "small" : ""}`}>
      <svg width="40" height="40" viewBox="0 0 64 64" aria-hidden="true">
        <rect x="1" y="1" width="62" height="62" rx="17" fill="#5264ce" />
        <path
          d="M18 10h19l12 12v29a3 3 0 0 1-3 3H18a3 3 0 0 1-3-3V13a3 3 0 0 1 3-3Z"
          fill="#ffffff"
        />
        <path d="M37 10v9a3 3 0 0 0 3 3h9Z" fill="#d7ddff" />
        <path
          d="m21.5 45 7-16 7 16M25 37h7m8-7h5m-2.5 0v15M40 45h5"
          fill="none"
          stroke="#5264ce"
          strokeWidth="2.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <g fill="#5264ce">
          <circle cx="28.5" cy="29" r="2.4" />
          <circle cx="21.5" cy="45" r="2.4" />
          <circle cx="35.5" cy="45" r="2.4" />
        </g>
      </svg>
      <span>PaperLoom</span>
    </span>
  );
}
