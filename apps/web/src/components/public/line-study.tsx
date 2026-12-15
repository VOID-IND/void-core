/** Contours for the different entry points to the platform. */
export function LineStudy({ label }: { label: string }) {
  if (label === "ABOUT VOID")
    return <div className="orbit-stamp" aria-hidden />;
  return (
    <svg className="line-study" viewBox="0 0 320 320" fill="none" aria-hidden>
      <defs>
        <linearGradient id="silver" x2="0.93" y2="0.45">
          <stop stopColor="#555" />
          <stop offset=".32" stopColor="#fff" />
          <stop offset=".65" stopColor="#404045" />
          <stop offset="1" stopColor="#e4e4ec" />
        </linearGradient>
      </defs>
      <g stroke="url(#silver)" strokeWidth="1.25">
        {Array.from({ length: 36 }, (_, i) =>
          label === "MARKETPLACE" ? (
            <rect
              key={i}
              x="70"
              y={39 + i * 3.55}
              width="180"
              height="115"
              rx="22"
              transform={"rotate(-23 160 160)"}
            />
          ) : label === "DEVELOPERS" ? (
            <rect
              key={i}
              x="62"
              y="62"
              width="196"
              height="196"
              rx="30"
              transform={"rotate(" + i * 2.5 + " 160 160)"}
            />
          ) : (
            <ellipse
              key={i}
              cx="160"
              cy="160"
              rx="130"
              ry="58"
              transform={"rotate(" + i * 5 + " 160 160)"}
            />
          ),
        )}
      </g>
    </svg>
  );
}
