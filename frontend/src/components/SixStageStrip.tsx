import React from 'react';
import type { StageSlotState, WorkflowStageId } from '../types/arrro';
import styles from './SixStageStrip.module.css';

const STAGE_ORDER: WorkflowStageId[] = ['REPORT', 'TRUST', 'RISK', 'PLACE', 'RUN', 'LEARN'];

function formatClockMs(tsMs: number | null): string {
  if (tsMs === null) return '—';
  const d = new Date(tsMs);
  const hh = String(d.getUTCHours()).padStart(2, '0');
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  const ss = String(d.getUTCSeconds()).padStart(2, '0');
  const ms = String(d.getUTCMilliseconds()).padStart(3, '0');
  return `${hh}:${mm}:${ss}.${ms}`;
}

interface SixStageStripProps {
  stages: Record<WorkflowStageId, StageSlotState>;
}

export const SixStageStrip: React.FC<SixStageStripProps> = ({ stages }) => {
  return (
    <div className={styles.strip} role="region" aria-label="Six-stage scheduling workflow">
      {STAGE_ORDER.map((id) => {
        const s = stages[id];
        const statusGlyph =
          s.status === 'active' ? 'RUN' : s.status === 'done' ? '✓' : '·';
        return (
          <div
            key={id}
            className={`${styles.stage} ${styles[`stage_${s.status}`]}`}
          >
            <div className={styles.topRow}>
              <div className={styles.codeLabel}>
                <span className={styles.code}>{s.code}</span>
                <span>{s.label}</span>
              </div>
              <span
                className={`${styles.stateGlyph} ${
                  s.status === 'done'
                    ? styles.stateGlyph_done
                    : s.status === 'active'
                      ? styles.stateGlyph_active
                      : ''
                }`}
              >
                {statusGlyph}
              </span>
            </div>
            <div
              className={`${styles.summary} ${!s.summary ? styles.summaryEmpty : ''}`}
              title={s.summary ?? 'Awaiting event'}
            >
              {s.summary ?? 'Awaiting event'}
            </div>
            <div className={styles.ts}>
              {s.ts_ms !== null ? `${formatClockMs(s.ts_ms)} UTC` : '—'}
            </div>
          </div>
        );
      })}
    </div>
  );
};

