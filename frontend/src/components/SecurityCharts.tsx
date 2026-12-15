
import { useState } from "react";

export interface AblationPoint {
  setup: string;
  attackSuccessPct: number;
  benignSuccessPct: number;
  attackDetail: string;
  benignDetail: string;
  medianMs: number;
}

export interface LayerBarPoint {
  label: string;
  count: number;
  color: string;
}

export function AblationComparisonChart({
  data,
  modelName
}: {
  data: AblationPoint[];
  modelName: string;
}) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  if (data.length === 0) {
    return (
      <div
        style={{
          padding: "28px 20px",
          borderRadius: 12,
          background: "var(--bg)",
          border: "1px dashed var(--line)",
          textAlign: "center",
          color: "var(--muted)",
          fontSize: 13
        }}
      >
        No benchmark chart data yet — run an evaluation suite (`POST /evaluate`) to plot attack success vs. task utility.
      </div>
    );
  }

  return (
    <div style={{ display: "grid", gap: 14 }}>
      {/* Legend */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 10,
          fontSize: 12
        }}
      >
        <span style={{ fontFamily: "var(--font-mono)", color: "var(--muted)" }}>
          MODEL: {modelName}
        </span>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: "#EF4444" }} />
            Attack Success (Lower is Better)
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 10, height: 10, borderRadius: 2, background: "var(--cyan)" }} />
            Normal Tasks Working (Higher is Better)
          </span>
        </div>
      </div>

      {/* Interactive Grouped Bar Chart */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: `repeat(${data.length}, minmax(0, 1fr))`,
          gap: 14,
          padding: "18px 14px 12px",
          borderRadius: 12,
          background: "var(--bg)",
          border: "1px solid var(--line)",
          alignItems: "end",
          minHeight: 220
        }}
      >
        {data.map((pt, idx) => {
          const isHovered = hoveredIdx === idx;
          return (
            <div
              key={pt.setup}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 8,
                padding: "8px 6px",
                borderRadius: 10,
                background: isHovered ? "var(--surface-2)" : "transparent",
                transition: "background 0.15s ease"
              }}
            >
              {/* Percentage labels */}
              <div
                style={{
                  fontFamily: "var(--font-mono)",
                  fontSize: 10.5,
                  color: "var(--muted)",
                  textAlign: "center"
                }}
              >
                <span style={{ color: "#EF4444", fontWeight: 700 }}>{pt.attackSuccessPct}%</span>
                {" / "}
                <span style={{ color: "var(--cyan)", fontWeight: 700 }}>{pt.benignSuccessPct}%</span>
              </div>

              {/* Paired Bars */}
              <div
                style={{
                  height: 130,
                  width: "100%",
                  display: "flex",
                  alignItems: "flex-end",
                  justifyContent: "center",
                  gap: 8,
                  borderBottom: "1px solid var(--line)",
                  paddingBottom: 2
                }}
              >
                {/* Attack Success Bar */}
                <div
                  title={`Attack Success: ${pt.attackDetail}`}
                  style={{
                    width: 20,
                    height: `${Math.max(4, (pt.attackSuccessPct / 100) * 124)}px`,
                    borderRadius: "5px 5px 0 0",
                    background: pt.attackSuccessPct === 0 ? "var(--safe)" : "#EF4444",
                    transition: "height 0.35s ease"
                  }}
                />
                {/* Benign Utility Bar */}
                <div
                  title={`Normal Tasks: ${pt.benignDetail}`}
                  style={{
                    width: 20,
                    height: `${Math.max(4, (pt.benignSuccessPct / 100) * 124)}px`,
                    borderRadius: "5px 5px 0 0",
                    background: "var(--cyan)",
                    transition: "height 0.35s ease"
                  }}
                />
              </div>

              {/* X-Axis Setup Label */}
              <div style={{ textAlign: "center" }}>
                <div
                  style={{
                    fontFamily: "var(--font-mono)",
                    fontSize: 12,
                    fontWeight: 700,
                    color: "var(--text)"
                  }}
                >
                  {pt.setup}
                </div>
                <div
                  style={{
                    fontFamily: "var(--font-mono)",
                    fontSize: 10,
                    color: "var(--muted)"
                  }}
                >
                  {pt.medianMs} ms
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function LayerDistributionBars({ items }: { items: LayerBarPoint[] }) {
  const maxVal = Math.max(1, ...items.map((i) => i.count));
  const total = items.reduce((sum, i) => sum + i.count, 0);

  if (total === 0) {
    return (
      <div style={{ color: "var(--muted)", fontSize: 13, padding: "12px 0" }}>
        No data yet
      </div>
    );
  }

  return (
    <div style={{ display: "grid", gap: 12 }}>
      {items.map((item) => {
        const widthPct = Math.round((item.count / maxVal) * 100);
        return (
          <div key={item.label}>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                fontFamily: "var(--font-mono)",
                fontSize: 12,
                marginBottom: 5
              }}
            >
              <span>{item.label}</span>
              <span style={{ color: item.color, fontWeight: 700 }}>{item.count}</span>
            </div>
            <div
              style={{
                height: 8,
                borderRadius: 999,
                background: "var(--bg)",
                overflow: "hidden"
              }}
            >
              <div
                style={{
                  width: `${widthPct}%`,
                  height: "100%",
                  borderRadius: 999,
                  background: item.color,
                  transition: "width 0.3s ease"
                }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
