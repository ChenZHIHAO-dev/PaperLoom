const labels: Record<string, [string, string]> = {
  attention: ["Attention", "Transformer architecture"],
  cache: ["KV Cache", "Memory management"],
  moe: ["MoE", "Sparse expert computation"],
  routing: ["Routing", "Token dispatch and combine"],
  serving: ["LLM Serving", "Inference scheduling"],
  speculative: ["Spec. Decoding", "Draft and verification"],
  quantization: ["Quantization", "Low-bit model representation"],
  rl: ["Learning", "Policy optimization"],
};
export function PaperCover({
  style,
  year,
  index = 0,
}: {
  style: string;
  year: number;
  index?: number;
}) {
  const label = labels[style] || labels.serving;
  const variant = index % 4;
  return (
    <div className={`paper-cover cover-${variant} cover-${style}`}>
      <div className="cover-top">
        <span>Technical schematic</span>
        <span>{year}</span>
      </div>
      <h3>{label[0]}</h3>
      <p>{label[1]}</p>
      <svg className="cover-art" viewBox="0 0 320 146" aria-hidden="true">
        {style === "routing" ? (
          <>
            {[0, 1, 2, 3].map((i) => (
              <rect
                key={i}
                x={26 + i * 20}
                y={62}
                width="12"
                height="12"
                rx="2"
                fill="currentColor"
                opacity=".7"
              />
            ))}
            <path
              d="M110 68h38M148 68l56-34M148 68l56 34"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              opacity=".45"
            />
            {[26, 88].map((y) => (
              <g key={y}>
                <rect
                  x="206"
                  y={y}
                  width="82"
                  height="34"
                  rx="6"
                  fill="none"
                  stroke="currentColor"
                  opacity=".5"
                />
                {[0, 1, 2].map((i) => (
                  <rect
                    key={i}
                    x={218 + i * 19}
                    y={y + 10}
                    width="11"
                    height="11"
                    rx="2"
                    fill="currentColor"
                    opacity=".55"
                  />
                ))}
              </g>
            ))}
          </>
        ) : style === "moe" ? (
          <>
            <path
              d="M48 73H112M112 73l62-42M112 73h62M112 73l62 42M210 31l62 42M210 73h62M210 115l62-42"
              stroke="currentColor"
              strokeWidth="1.5"
              fill="none"
              opacity=".36"
            />
            {[31, 73, 115].map((y, i) => (
              <g key={y}>
                <rect
                  x="174"
                  y={y - 14}
                  width="36"
                  height="28"
                  rx="6"
                  fill="currentColor"
                  opacity={i === 1 ? ".8" : ".18"}
                />
                <rect
                  x={20 + i * 13}
                  y={56 + i * 11}
                  width="12"
                  height="12"
                  rx="2"
                  fill="currentColor"
                  opacity=".8"
                />
              </g>
            ))}
            <circle cx="112" cy="73" r="15" fill="currentColor" opacity=".15" />
            <circle cx="272" cy="73" r="9" fill="currentColor" opacity=".7" />
          </>
        ) : style === "cache" || style === "quantization" ? (
          <>
            {[0, 1, 2, 3, 4, 5].map((_, i) => (
              <g key={i}>
                {[0, 1, 2].map((j) => (
                  <rect
                    key={j}
                    x={39 + i * 39}
                    y={22 + j * 35}
                    width="29"
                    height="27"
                    rx="5"
                    fill="currentColor"
                    opacity={i < 3 ? ".14" : j === 1 ? ".75" : ".35"}
                  />
                ))}
              </g>
            ))}
            <path d="M28 130h265" stroke="currentColor" opacity=".2" />
          </>
        ) : style === "speculative" ? (
          <>
            {[0, 1, 2, 3, 4].map((_, i) => (
              <g key={i}>
                <rect
                  x={28 + i * 55}
                  y={37}
                  width="38"
                  height="24"
                  rx="7"
                  fill="currentColor"
                  opacity=".18"
                />
                <rect
                  x={28 + i * 55}
                  y={83}
                  width="38"
                  height="24"
                  rx="7"
                  fill="currentColor"
                  opacity={i === 4 ? ".18" : ".65"}
                />
                <path
                  d={`M${47 + i * 55} 64v14`}
                  stroke="currentColor"
                  opacity=".3"
                />
              </g>
            ))}
            <path d="M28 118h258" stroke="currentColor" opacity=".15" />
          </>
        ) : (
          <>
            {[0, 1, 2, 3, 4].map((i) => (
              <g key={i}>
                {[0, 1, 2, 3, 4].map((j) => (
                  <g key={j}>
                    <line
                      x1={39 + i * 58}
                      y1="35"
                      x2={39 + j * 58}
                      y2="111"
                      stroke="currentColor"
                      strokeWidth={i === j ? 2 : 1}
                      opacity={i === j ? ".6" : ".09"}
                    />
                  </g>
                ))}
              </g>
            ))}
            {[0, 1, 2, 3, 4].map((i) => (
              <g key={i}>
                <rect
                  x={29 + i * 58}
                  y="16"
                  width="20"
                  height="20"
                  rx="5"
                  fill="currentColor"
                  opacity=".75"
                />
                <rect
                  x={29 + i * 58}
                  y="110"
                  width="20"
                  height="20"
                  rx="5"
                  fill="currentColor"
                  opacity=".25"
                />
              </g>
            ))}
          </>
        )}
      </svg>
      <div className="cover-bottom">
        <span>Illustrated preview</span>
        <span className="cover-mark">PL</span>
      </div>
    </div>
  );
}
