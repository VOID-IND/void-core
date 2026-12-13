export function Threads() {
  return (
    <svg
      className="vp-threads"
      aria-hidden
      viewBox="0 0 1440 440"
      preserveAspectRatio="none"
      fill="none"
    >
      {Array.from({ length: 34 }, (_, i) => (
        <path
          key={i}
          stroke="currentColor"
          strokeWidth=".8"
          d={`M-20 ${42 + i * 6} C230 ${435 - i * 9} 325 ${-50 + i * 10} 730 305 S1220 ${-50 + i * 12} 1460 ${184 - i * 5}`}
        />
      ))}
    </svg>
  );
}

export function WorkspaceArt({ id }: { id: string }) {
  return (
    <svg
      className="vp-work-art"
      viewBox="0 0 280 124"
      fill="none"
      stroke="#555"
      aria-hidden
    >
      {id === "planning" ? (
        <>
          {Array.from({ length: 9 }, (_, i) => (
            <path
              key={i}
              d={`M${20 + i * 30} 0v124`}
              stroke="#ffffff14"
              strokeDasharray="3 3"
            />
          ))}
          <path d="M95 25v35h70v35" stroke="#81b5ff" />
          {[30, 85, 155].map((x, i) => (
            <g key={x}>
              <rect
                x={x}
                y={14 + i * 35}
                width={i === 1 ? 112 : 86}
                height="22"
                rx="8"
                fill="#202327"
              />
              <circle
                cx={x + 12}
                cy={25 + i * 35}
                r="4"
                fill={i === 0 ? "#87d5b3" : "#87b4ff"}
                stroke="none"
              />
              <path d={`M${x + 25} ${25 + i * 35}h42`} stroke="#aaa" />
            </g>
          ))}
        </>
      ) : id === "ingestion" ? (
        <>
          {[-1, 1, 0].map((i) => (
            <g
              key={i}
              transform={`translate(${i * 45} ${i === 0 ? 0 : 10}) rotate(${i * 13} 140 64)`}
            >
              <rect
                x="100"
                y="14"
                width="80"
                height="94"
                rx="9"
                fill="#191919"
              />
              <path
                d="M114 32h22m-22 14h51m-51 10h38m-38 10h48m-48 10h27"
                stroke={i ? "#666" : "#aaa"}
                strokeWidth="3"
                strokeLinecap="round"
              />
              <path d="M114 56h32" stroke="#88d8b6" strokeWidth="4" />
            </g>
          ))}
        </>
      ) : (
        <>
          {Array.from({ length: 8 }, (_, i) => {
            const x = 140 + 104 * Math.cos((i * Math.PI) / 4),
              y = 62 + 50 * Math.sin((i * Math.PI) / 4);
            return (
              <g key={i}>
                <path
                  d={`M140 62Q${x} 62 ${x} ${y}`}
                  stroke="#7293b7"
                  strokeDasharray="3 3"
                />
                <circle
                  cx={x}
                  cy={y}
                  r="6"
                  fill={i % 2 ? "#93b6df" : "#242424"}
                />
              </g>
            );
          })}
          <rect x="118" y="40" width="44" height="44" rx="12" fill="#eee" />
          <rect x="132" y="54" width="16" height="16" rx="3" fill="#121212" />
        </>
      )}
    </svg>
  );
}
