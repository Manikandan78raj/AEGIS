import React from "react";
import { TopologyEdge, TopologyNode } from "../types";

interface TopologyViewProps {
  nodes: TopologyNode[];
  edges: TopologyEdge[];
  selectedService: string | null;
  onSelectService: (service: string) => void;
  rootCauseService?: string | null;
}

// Fixed architectural coordinates for 11 Boutique microservices
const NODE_COORDINATES: Record<string, { x: number; y: number }> = {
  loadgenerator: { x: 80, y: 150 },
  frontend: { x: 220, y: 150 },
  checkoutservice: { x: 420, y: 80 },
  recommendationservice: { x: 420, y: 220 },
  cartservice: { x: 620, y: 40 },
  paymentservice: { x: 620, y: 95 },
  shippingservice: { x: 620, y: 150 },
  emailservice: { x: 620, y: 205 },
  currencyservice: { x: 620, y: 260 },
  productcatalogservice: { x: 620, y: 315 },
  adservice: { x: 420, y: 320 },
};

export const TopologyView: React.FC<TopologyViewProps> = ({
  nodes,
  edges,
  selectedService,
  onSelectService,
  rootCauseService,
}) => {
  return (
    <div className="bg-[#111827] rounded-xl border border-gray-800 p-5 flex flex-col h-full">
      <div className="flex items-center justify-between mb-3">
        <div>
          <h2 className="text-sm font-semibold text-gray-200">Interactive Call Dependency Graph</h2>
          <p className="text-xs text-gray-400">gRPC/HTTP call topology with live failure propagation tracking</p>
        </div>
        {rootCauseService && (
          <div className="flex items-center space-x-2 px-2.5 py-1 rounded bg-red-500/10 border border-red-500/30 text-xs text-red-400 font-mono">
            <span className="w-2 h-2 rounded-full bg-red-500 animate-ping" />
            <span>Root Cause: {rootCauseService}</span>
          </div>
        )}
      </div>

      <div className="relative flex-1 min-h-[380px] w-full bg-gray-950/60 rounded-lg border border-gray-900 overflow-hidden flex items-center justify-center">
        <svg viewBox="0 0 740 370" className="w-full h-full max-h-[420px]">
          <defs>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="18"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#4b5563" />
            </marker>
            <marker
              id="arrow-danger"
              viewBox="0 0 10 10"
              refX="18"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#ef4444" />
            </marker>
          </defs>

          {/* Render edges */}
          {edges.map((edge) => {
            const src = NODE_COORDINATES[edge.source] || { x: 100, y: 100 };
            const tgt = NODE_COORDINATES[edge.target] || { x: 200, y: 200 };
            const isDegraded = edge.is_degraded || edge.target === rootCauseService;

            return (
              <line
                key={`${edge.source}-${edge.target}`}
                x1={src.x}
                y1={src.y}
                x2={tgt.x}
                y2={tgt.y}
                stroke={isDegraded ? "#ef4444" : "#374151"}
                strokeWidth={isDegraded ? 2.5 : 1.2}
                strokeDasharray={isDegraded ? "4 2" : undefined}
                markerEnd={isDegraded ? "url(#arrow-danger)" : "url(#arrow)"}
                className={isDegraded ? "animate-pulse" : undefined}
              />
            );
          })}

          {/* Render nodes */}
          {nodes.map((node) => {
            const coord = NODE_COORDINATES[node.id] || { x: 100, y: 100 };
            const isSelected = selectedService === node.id;
            const isRootCause = rootCauseService === node.id;
            const isCritical = isRootCause || node.risk_score >= 0.75;
            const isWarning = !isCritical && node.risk_score >= 0.50;

            let fill = "#1f2937";
            let stroke = "#4b5563";

            if (isCritical) {
              fill = "#450a0a";
              stroke = "#ef4444";
            } else if (isWarning) {
              fill = "#451a03";
              stroke = "#f59e0b";
            } else if (isSelected) {
              stroke = "#3b82f6";
            }

            return (
              <g
                key={node.id}
                onClick={() => onSelectService(node.id)}
                className="cursor-pointer transition-transform hover:scale-105"
              >
                {/* Ping ring for root cause */}
                {isRootCause && (
                  <circle
                    cx={coord.x}
                    cy={coord.y}
                    r={22}
                    fill="none"
                    stroke="#ef4444"
                    strokeWidth={2}
                    className="animate-pulse-ring"
                  />
                )}

                {/* Node circle */}
                <circle
                  cx={coord.x}
                  cy={coord.y}
                  r={15}
                  fill={fill}
                  stroke={stroke}
                  strokeWidth={isSelected ? 3 : 1.8}
                />

                {/* Node label */}
                <text
                  x={coord.x}
                  y={coord.y + 24}
                  textAnchor="middle"
                  fill={isCritical ? "#f87171" : "#e5e7eb"}
                  fontSize={9.5}
                  fontFamily="monospace"
                  fontWeight={isSelected || isRootCause ? "bold" : "normal"}
                >
                  {node.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
};
