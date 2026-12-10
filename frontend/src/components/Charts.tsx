"use client";

import React from "react";
import { Group } from "@visx/group";
import { scaleLinear } from "@visx/scale";
import { LinePath } from "@visx/shape";
import { AxisBottom, AxisLeft } from "@visx/axis";

export interface ReliabilityBin {
  bin_index: number;
  lower: number;
  upper: number;
  mean_predicted: number | null;
  empirical_rate: number | null;
  count: number;
}

export function ReliabilityChart({
  modelBins,
  baselineBins,
}: {
  modelBins: ReliabilityBin[];
  baselineBins: ReliabilityBin[];
}) {
  const width = 520;
  const height = 280;
  const margin = { top: 20, right: 90, bottom: 36, left: 46 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const xScale = scaleLinear<number>({ domain: [0, 1], range: [0, innerW] });
  const yScale = scaleLinear<number>({ domain: [0, 1], range: [innerH, 0] });

  const modelPts = modelBins
    .filter((b) => b.mean_predicted !== null && b.empirical_rate !== null)
    .map((b) => ({ x: b.mean_predicted as number, y: b.empirical_rate as number, n: b.count }));

  const basePts = baselineBins
    .filter((b) => b.mean_predicted !== null && b.empirical_rate !== null)
    .map((b) => ({ x: b.mean_predicted as number, y: b.empirical_rate as number, n: b.count }));

  const lastModel = modelPts[modelPts.length - 1];
  const lastBase = basePts[basePts.length - 1];

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full max-w-[540px] h-auto"
      role="img"
      aria-label="Calibration reliability diagram"
    >
      <Group left={margin.left} top={margin.top}>
        {/* Perfect calibration diagonal (1px dashed) */}
        <line
          x1={xScale(0)}
          y1={yScale(0)}
          x2={xScale(1)}
          y2={yScale(1)}
          stroke="var(--fg-muted)"
          strokeWidth={1}
          strokeDasharray="3,3"
        />
        <text
          x={xScale(0.95) + 6}
          y={yScale(0.95)}
          fontSize={10}
          fill="var(--fg-muted)"
          fontFamily="var(--font-mono)"
        >
          Ideal
        </text>

        {/* Baseline 1px dotted */}
        {basePts.length >= 2 && (
          <LinePath
            data={basePts}
            x={(d) => xScale(d.x)}
            y={(d) => yScale(d.y)}
            stroke="var(--fg-muted)"
            strokeWidth={1}
            strokeDasharray="1,3"
          />
        )}
        {basePts.map((pt, i) => (
          <rect
            key={`b-${i}`}
            x={xScale(pt.x) - 3}
            y={yScale(pt.y) - 3}
            width={6}
            height={6}
            fill="var(--bg)"
            stroke="var(--fg-muted)"
            strokeWidth={1}
          />
        ))}
        {lastBase && (
          <text
            x={xScale(lastBase.x) + 8}
            y={yScale(lastBase.y) + 3}
            fontSize={10}
            fill="var(--fg-muted)"
            fontFamily="var(--font-mono)"
          >
            Baseline
          </text>
        )}

        {/* Model 1px solid black/white */}
        <LinePath
          data={modelPts}
          x={(d) => xScale(d.x)}
          y={(d) => yScale(d.y)}
          stroke="var(--fg)"
          strokeWidth={1.25}
        />
        {modelPts.map((pt, i) => (
          <g key={`m-${i}`}>
            <rect
              x={xScale(pt.x) - 3}
              y={yScale(pt.y) - 3}
              width={6}
              height={6}
              fill="var(--fg)"
            />
            <text
              x={xScale(pt.x)}
              y={yScale(pt.y) - 8}
              textAnchor="middle"
              fontSize={9}
              fill="var(--fg-muted)"
              fontFamily="var(--font-mono)"
            >
              n={pt.n}
            </text>
          </g>
        ))}
        {lastModel && (
          <text
            x={xScale(lastModel.x) + 8}
            y={yScale(lastModel.y) + 3}
            fontSize={10}
            fontWeight={600}
            fill="var(--fg)"
            fontFamily="var(--font-mono)"
          >
            Cite &amp; Invest
          </text>
        )}

        <AxisBottom
          top={innerH}
          scale={xScale}
          numTicks={5}
          stroke="var(--fg)"
          tickStroke="var(--fg)"
          tickLabelProps={() => ({
            fill: "var(--fg-muted)",
            fontSize: 10,
            fontFamily: "var(--font-mono)",
            textAnchor: "middle",
          })}
        />
        <AxisLeft
          scale={yScale}
          numTicks={5}
          stroke="var(--fg)"
          tickStroke="var(--fg)"
          tickLabelProps={() => ({
            fill: "var(--fg-muted)",
            fontSize: 10,
            fontFamily: "var(--font-mono)",
            textAnchor: "end",
            dx: -4,
            dy: 3,
          })}
        />
      </Group>
    </svg>
  );
}

export function NavCurveChart({
  logs,
}: {
  logs: Array<{ rebalance_date: string; nav_after_cost: number; cash_weight: number }>;
}) {
  if (logs.length === 0) return null;
  const width = 520;
  const height = 220;
  const margin = { top: 18, right: 64, bottom: 32, left: 48 };
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const navs = logs.map((l) => l.nav_after_cost);
  const minNav = Math.min(0.95, ...navs) * 0.99;
  const maxNav = Math.max(1.05, ...navs) * 1.01;

  const xScale = scaleLinear<number>({
    domain: [0, Math.max(1, logs.length - 1)],
    range: [0, innerW],
  });
  const yScale = scaleLinear<number>({ domain: [minNav, maxNav], range: [innerH, 0] });

  const pts = logs.map((l, idx) => ({ idx, nav: l.nav_after_cost, dt: l.rebalance_date }));
  const last = pts[pts.length - 1];

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full max-w-[540px] h-auto"
      role="img"
      aria-label="Walk-forward portfolio NAV curve"
    >
      <Group left={margin.left} top={margin.top}>
        <line
          x1={0}
          y1={yScale(1.0)}
          x2={innerW}
          y2={yScale(1.0)}
          stroke="var(--border)"
          strokeWidth={1}
          strokeDasharray="3,3"
        />
        <LinePath
          data={pts}
          x={(d) => xScale(d.idx)}
          y={(d) => yScale(d.nav)}
          stroke="var(--fg)"
          strokeWidth={1.25}
        />
        {pts.map((p) => (
          <circle key={p.idx} cx={xScale(p.idx)} cy={yScale(p.nav)} r={2.5} fill="var(--fg)" />
        ))}
        {last && (
          <text
            x={xScale(last.idx) + 6}
            y={yScale(last.nav) + 3}
            fontSize={10}
            fontFamily="var(--font-mono)"
            fill="var(--fg)"
          >
            {last.nav.toFixed(3)}x
          </text>
        )}
        <AxisBottom
          top={innerH}
          scale={xScale}
          numTicks={Math.min(5, logs.length)}
          tickFormat={(v) => {
            const i = Math.round(Number(v));
            return logs[i]?.rebalance_date.slice(2, 7) ?? "";
          }}
          stroke="var(--fg)"
          tickStroke="var(--fg)"
          tickLabelProps={() => ({
            fill: "var(--fg-muted)",
            fontSize: 9,
            fontFamily: "var(--font-mono)",
            textAnchor: "middle",
          })}
        />
        <AxisLeft
          scale={yScale}
          numTicks={4}
          stroke="var(--fg)"
          tickStroke="var(--fg)"
          tickLabelProps={() => ({
            fill: "var(--fg-muted)",
            fontSize: 10,
            fontFamily: "var(--font-mono)",
            textAnchor: "end",
            dx: -4,
            dy: 3,
          })}
        />
      </Group>
    </svg>
  );
}
