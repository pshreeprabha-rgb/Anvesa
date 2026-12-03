import React, { useEffect, useState } from 'react';
import { Button, StatusBadge } from './ui/Primitives';
import styles from './HowItWorksPanel.module.css';

interface StepDef {
  id: number;
  code: string;
  title: string;
  detail: string;
}

const STEPS: StepDef[] = [
  {
    id: 0,
    code: '01',
    title: 'Image Input',
    detail:
      'A bottle image leaves the conveyor belt with resource requirements and a strict latency deadline.',
  },
  {
    id: 1,
    code: '02',
    title: 'Resource Reports',
    detail:
      'All four edge nodes send claimed CPU, RAM, bandwidth, latency, and queue reports. A faulty node may send stale or dishonest numbers.',
  },
  {
    id: 2,
    code: '03',
    title: 'Trust Evaluation',
    detail:
      'ARRRO scores each resource per node for reliability and uncertainty using report freshness and prior execution accuracy.',
  },
  {
    id: 3,
    code: '04',
    title: 'Risk Calculation',
    detail:
      'For each feasible candidate, ARRRO combines normalized performance cost with λ × risk so uncertain nodes carry a penalty.',
  },
  {
    id: 4,
    code: '05',
    title: 'Placement',
    detail:
      'The scheduler dispatches the image task to the node with the lowest objective (cost + λ × risk), bypassing unreliable nodes.',
  },
  {
    id: 5,
    code: '06',
    title: 'Node Execution',
    detail:
      'The chosen edge node runs bottle defect inspection and returns PASS or DEFECT along with actual execution latency.',
  },
  {
    id: 6,
    code: '07',
    title: 'Feedback Loop',
    detail:
      'ARRRO compares actual latency against predicted latency (error_ms) and updates node trust so future placements adapt.',
  },
];

export const HowItWorksPanel: React.FC = () => {
  const [stepIdx, setStepIdx] = useState(0);
  const [autoPlay, setAutoPlay] = useState(false);

  useEffect(() => {
    if (!autoPlay) return;
    const t = window.setInterval(() => {
      setStepIdx((s) => (s + 1) % STEPS.length);
    }, 2000);
    return () => window.clearInterval(t);
  }, [autoPlay]);

  const active = STEPS[stepIdx];

  return (
    <div className={styles.wrap}>
      <div className={styles.controls}>
        <div className={styles.stepTabs}>
          {STEPS.map((s) => (
            <Button
              key={s.id}
              variant={stepIdx === s.id ? 'active' : 'default'}
              onClick={() => {
                setAutoPlay(false);
                setStepIdx(s.id);
              }}
            >
              {`${s.code} ${s.title}`}
            </Button>
          ))}
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          <Button
            onClick={() => {
              setAutoPlay(false);
              setStepIdx((s) => (s - 1 + STEPS.length) % STEPS.length);
            }}
          >
            ‹ Prev
          </Button>
          <Button
            variant={autoPlay ? 'active' : 'default'}
            onClick={() => setAutoPlay((v) => !v)}
          >
            {autoPlay ? 'Pause' : 'Auto-Step'}
          </Button>
          <Button
            onClick={() => {
              setAutoPlay(false);
              setStepIdx((s) => (s + 1) % STEPS.length);
            }}
          >
            Next ›
          </Button>
        </div>
      </div>

      <div className={styles.svgWrap}>
        <svg
          viewBox="0 0 760 290"
          className={styles.svg}
          role="img"
          aria-label="ARRRO conceptual architecture diagram"
        >
          <defs>
            <marker
              id="hiw-arrow-accent"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--color-accent)" />
            </marker>
            <marker
              id="hiw-arrow-info"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--color-info)" />
            </marker>
            <marker
              id="hiw-arrow-healthy"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--color-healthy)" />
            </marker>
          </defs>

          {/* Image Source */}
          <rect
            x="20"
            y="102"
            width="126"
            height="76"
            rx="3"
            fill={stepIdx === 0 ? 'var(--color-accent-dim)' : 'var(--color-panel)'}
            stroke={stepIdx === 0 ? 'var(--color-accent)' : 'var(--color-border)'}
            strokeWidth={stepIdx === 0 ? '2' : '1'}
          />
          <text
            x="83"
            y="132"
            textAnchor="middle"
            fill="var(--color-text)"
            fontSize="11"
            fontFamily="var(--font-mono)"
            fontWeight="600"
          >
            IMAGE SOURCE
          </text>
          <text
            x="83"
            y="150"
            textAnchor="middle"
            fill="var(--color-text-2)"
            fontSize="10"
            fontFamily="var(--font-mono)"
          >
            MVTec Bottle Belt
          </text>

          {/* Arrow: Image Source -> Scheduler */}
          <line
            x1="146"
            y1="140"
            x2="220"
            y2="140"
            stroke={stepIdx === 0 ? 'var(--color-accent)' : 'var(--color-border)'}
            strokeWidth={stepIdx === 0 ? '2.2' : '1.2'}
            markerEnd="url(#hiw-arrow-accent)"
          />

          {/* Scheduler Container */}
          <rect
            x="224"
            y="50"
            width="230"
            height="180"
            rx="3"
            fill="var(--color-surface)"
            stroke={
              stepIdx >= 2 && stepIdx <= 4
                ? 'var(--color-accent)'
                : 'var(--color-border)'
            }
            strokeWidth={stepIdx >= 2 && stepIdx <= 4 ? '2' : '1'}
          />
          <text
            x="339"
            y="72"
            textAnchor="middle"
            fill="var(--color-accent)"
            fontSize="11"
            fontFamily="var(--font-mono)"
            fontWeight="600"
          >
            ARRRO SCHEDULER
          </text>

          {/* Trust Evaluation Box */}
          <rect
            x="244"
            y="88"
            width="190"
            height="42"
            rx="2"
            fill={stepIdx === 2 ? 'var(--color-accent-dim)' : 'var(--color-panel)'}
            stroke={stepIdx === 2 ? 'var(--color-accent)' : 'var(--color-border)'}
            strokeWidth={stepIdx === 2 ? '1.6' : '1'}
          />
          <text
            x="339"
            y="107"
            textAnchor="middle"
            fill="var(--color-text)"
            fontSize="10"
            fontFamily="var(--font-mono)"
            fontWeight="600"
          >
            03 TRUST EVALUATION
          </text>
          <text
            x="339"
            y="122"
            textAnchor="middle"
            fill="var(--color-text-2)"
            fontSize="9"
            fontFamily="var(--font-mono)"
          >
            reliability &amp; uncertainty
          </text>

          {/* Risk & Placement Box */}
          <rect
            x="244"
            y="142"
            width="190"
            height="48"
            rx="2"
            fill={
              stepIdx === 3 || stepIdx === 4
                ? 'var(--color-accent-dim)'
                : 'var(--color-panel)'
            }
            stroke={
              stepIdx === 3 || stepIdx === 4
                ? 'var(--color-accent)'
                : 'var(--color-border)'
            }
            strokeWidth={stepIdx === 3 || stepIdx === 4 ? '1.6' : '1'}
          />
          <text
            x="339"
            y="162"
            textAnchor="middle"
            fill="var(--color-text)"
            fontSize="10"
            fontFamily="var(--font-mono)"
            fontWeight="600"
          >
            04 RISK + 05 PLACEMENT
          </text>
          <text
            x="339"
            y="178"
            textAnchor="middle"
            fill="var(--color-text-2)"
            fontSize="9"
            fontFamily="var(--font-mono)"
          >
            min(cost + λ × risk)
          </text>

          {/* Four Edge Nodes */}
          {['node-a', 'node-b', 'node-c', 'node-d'].map((nid, idx) => {
            const y = 32 + idx * 62;
            const isExec = stepIdx === 5 && nid === 'node-d';
            const isFaultDemo = nid === 'node-c';
            return (
              <g key={nid}>
                {/* Report arrow: Node -> Scheduler */}
                <path
                  d={`M 560 ${y + 12} C 510 ${y + 12}, 500 108, 454 108`}
                  fill="none"
                  stroke={stepIdx === 1 ? 'var(--color-info)' : 'var(--color-border)'}
                  strokeWidth={stepIdx === 1 ? '1.8' : '1'}
                  strokeDasharray="4 3"
                  markerEnd="url(#hiw-arrow-info)"
                />

                {/* Task movement arrow: Scheduler -> Node */}
                <path
                  d={`M 454 166 C 500 166, 510 ${y + 28}, 556 ${y + 28}`}
                  fill="none"
                  stroke={
                    stepIdx === 4 && nid === 'node-d'
                      ? 'var(--color-accent)'
                      : 'var(--color-border)'
                  }
                  strokeWidth={stepIdx === 4 && nid === 'node-d' ? '2.2' : '1'}
                  markerEnd="url(#hiw-arrow-accent)"
                />

                <rect
                  x="560"
                  y={y}
                  width="172"
                  height="44"
                  rx="3"
                  fill={isExec ? 'var(--color-healthy-dim)' : 'var(--color-panel)'}
                  stroke={
                    isExec
                      ? 'var(--color-healthy)'
                      : isFaultDemo && stepIdx >= 1 && stepIdx <= 4
                        ? 'var(--color-warning)'
                        : 'var(--color-border)'
                  }
                  strokeWidth={isExec ? '1.8' : '1'}
                />
                <text
                  x="574"
                  y={y + 18}
                  fill="var(--color-text)"
                  fontSize="11"
                  fontFamily="var(--font-mono)"
                  fontWeight="600"
                >
                  {nid.toUpperCase()}
                </text>
                <text
                  x="574"
                  y={y + 34}
                  fill="var(--color-text-2)"
                  fontSize="9"
                  fontFamily="var(--font-mono)"
                >
                  {isFaultDemo
                    ? 'may misreport / overload'
                    : 'executes inspection'}
                </text>
              </g>
            );
          })}

          {/* Feedback Arrow: Nodes -> Trust Evaluation */}
          <path
            d="M 646 258 L 646 274 L 339 274 L 339 232"
            fill="none"
            stroke={stepIdx === 6 ? 'var(--color-healthy)' : 'var(--color-border)'}
            strokeWidth={stepIdx === 6 ? '2.2' : '1'}
            markerEnd="url(#hiw-arrow-healthy)"
          />
          <text
            x="492"
            y="268"
            textAnchor="middle"
            fill={stepIdx === 6 ? 'var(--color-healthy)' : 'var(--color-text-2)'}
            fontSize="10"
            fontFamily="var(--font-mono)"
            fontWeight="600"
          >
            07 FEEDBACK (actual − predicted latency → trust update)
          </text>
        </svg>
      </div>

      <div className={styles.captionBox}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <StatusBadge tone="accent">{`STEP ${active.code} / 07`}</StatusBadge>
          <span className={styles.captionTitle}>{active.title}</span>
        </div>
        <div className={styles.captionText}>{active.detail}</div>
      </div>
    </div>
  );
};

