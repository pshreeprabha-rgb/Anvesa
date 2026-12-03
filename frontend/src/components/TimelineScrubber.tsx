import React, { useMemo, useState } from 'react';
import type { ArrroEvent, ViewRole } from '../types/arrro';
import { Button, EmptyState, StatusBadge } from './ui/Primitives';
import styles from './TimelineScrubber.module.css';

interface TimelineScrubberProps {
  /** Must already be filtered via projectStateForView for Scheduler isolation */
  events: ArrroEvent[];
  minTsMs: number | null;
  maxTsMs: number | null;
  cursorMs: number | null;
  isReplayMode: boolean;
  isPlaying: boolean;
  speed: number;
  viewRole: ViewRole;
  onTogglePlay: () => void;
  onSeekMs: (tsMs: number) => void;
  onStepEvents: (delta: -1 | 1) => void;
  onChangeSpeed: (speed: number) => void;
  onEnterReplayAt?: (tsMs: number) => void;
}

interface MarkerSpec {
  key: string;
  ev: ArrroEvent;
  pct: number;
  glyph: string;
  color: string;
  kindLabel: string;
}

function formatRelMs(ms: number): string {
  const sec = Math.max(0, ms) / 1000;
  return `${sec.toFixed(2)}s`;
}

function markerForEvent(ev: ArrroEvent): {
  glyph: string;
  color: string;
  kindLabel: string;
} | null {
  switch (ev.event) {
    case 'part_released':
      return { glyph: '○', color: 'var(--color-info)', kindLabel: 'ARRIVAL' };
    case 'placement_decided':
      return { glyph: '◆', color: 'var(--color-accent)', kindLabel: 'DECISION' };
    case 'execution_finished':
      return ev.success
        ? { glyph: '✓', color: 'var(--color-healthy)', kindLabel: 'COMPLETE' }
        : { glyph: '✕', color: 'var(--color-fault)', kindLabel: 'DEADLINE MISS' };
    case 'feedback_applied':
      return { glyph: '▲', color: 'var(--color-warning)', kindLabel: 'TRUST UPDATE' };
    case 'fault_injected':
    case 'fault_cleared':
      return { glyph: '■', color: 'var(--color-fault)', kindLabel: ev.event.toUpperCase() };
    default:
      return null;
  }
}

export const TimelineScrubber: React.FC<TimelineScrubberProps> = ({
  events,
  minTsMs,
  maxTsMs,
  cursorMs,
  isReplayMode,
  isPlaying,
  speed,
  viewRole,
  onTogglePlay,
  onSeekMs,
  onStepEvents,
  onChangeSpeed,
  onEnterReplayAt,
}) => {
  const [selectedMarker, setSelectedMarker] = useState<ArrroEvent | null>(null);

  const span =
    minTsMs !== null && maxTsMs !== null ? Math.max(1, maxTsMs - minTsMs) : 1;
  const activeCursor = cursorMs ?? maxTsMs ?? minTsMs ?? 0;
  const relCurrent = minTsMs !== null ? Math.max(0, activeCursor - minTsMs) : 0;
  const relTotal = minTsMs !== null && maxTsMs !== null ? Math.max(0, maxTsMs - minTsMs) : 0;

  const markers = useMemo<MarkerSpec[]>(() => {
    if (minTsMs === null || maxTsMs === null) return [];
    const out: MarkerSpec[] = [];
    for (let i = 0; i < events.length; i++) {
      const ev = events[i];
      const spec = markerForEvent(ev);
      if (!spec) continue;
      const pct = Math.max(0, Math.min(100, ((ev.ts_ms - minTsMs) / span) * 100));
      out.push({
        key: `${ev.event}-${ev.ts_ms}-${i}`,
        ev,
        pct,
        ...spec,
      });
    }
    return out;
  }, [events, minTsMs, maxTsMs, span]);

  if (minTsMs === null || maxTsMs === null || events.length === 0) {
    return (
      <EmptyState message="Event timeline not available yet. Start an experiment or load a run to scrub." />
    );
  }

  return (
    <div className={styles.wrap}>
      <div className={styles.controlsRow}>
        <div className={styles.btnGroup}>
          <Button
            variant="primary"
            onClick={onTogglePlay}
            disabled={!isReplayMode}
            title={!isReplayMode ? 'Switch to Replay mode to play/pause scrubber' : undefined}
          >
            {isPlaying ? 'Pause' : 'Play'}
          </Button>
          <Button
            onClick={() => onStepEvents(-1)}
            disabled={!isReplayMode}
          >
            ‹ Prev Event
          </Button>
          <Button
            onClick={() => onStepEvents(1)}
            disabled={!isReplayMode}
          >
            Next Event ›
          </Button>
          {[0.5, 1, 2, 4].map((spd) => (
            <Button
              key={spd}
              variant={speed === spd ? 'active' : 'default'}
              onClick={() => onChangeSpeed(spd)}
              disabled={!isReplayMode}
            >
              {`${spd}x`}
            </Button>
          ))}
        </div>

        <div className={styles.clockReadout}>
          <span>{`${formatRelMs(relCurrent)} / ${formatRelMs(relTotal)}`}</span>
          <span style={{ color: 'var(--color-text-2)', marginLeft: 10 }}>
            {`events: ${events.filter((e) => e.ts_ms <= activeCursor).length}/${events.length}`}
          </span>
        </div>
      </div>

      <div className={styles.trackBox}>
        <input
          type="range"
          min={minTsMs}
          max={maxTsMs}
          step={5}
          value={Math.min(maxTsMs, Math.max(minTsMs, activeCursor))}
          onChange={(e) => {
            const val = Number(e.target.value);
            if (isReplayMode) {
              onSeekMs(val);
            } else {
              onEnterReplayAt?.(val);
            }
          }}
          className={styles.slider}
          aria-label="Timeline scrubber"
        />
        <div className={styles.markersLayer}>
          {markers.map((m) => {
            const isSelected = selectedMarker === m.ev;
            return (
              <button
                key={m.key}
                type="button"
                className={`${styles.markerBtn} ${
                  isSelected ? styles.markerBtnSelected : ''
                }`}
                style={{ left: `${m.pct}%`, color: m.color }}
                title={`${m.kindLabel} @ ${formatRelMs(m.ev.ts_ms - minTsMs)}`}
                onClick={() => {
                  setSelectedMarker(m.ev);
                  if (isReplayMode) {
                    onSeekMs(m.ev.ts_ms);
                  } else {
                    onEnterReplayAt?.(m.ev.ts_ms);
                  }
                }}
              >
                {m.glyph}
              </button>
            );
          })}
        </div>
      </div>

      <div className={styles.legendRow}>
        <div className={styles.legendItems}>
          <span style={{ color: 'var(--color-info)' }}>○ Arrival</span>
          <span style={{ color: 'var(--color-accent)' }}>◆ Decision/Assign</span>
          <span style={{ color: 'var(--color-healthy)' }}>✓ Complete</span>
          <span style={{ color: 'var(--color-fault)' }}>✕ Deadline Miss</span>
          <span style={{ color: 'var(--color-warning)' }}>▲ Trust Update</span>
          {viewRole === 'inspector' && (
            <span style={{ color: 'var(--color-fault)' }}>■ Fault Injected/Cleared</span>
          )}
        </div>
        <span>
          {isReplayMode
            ? 'REPLAY CLOCK · SEEK REBUILDS ALL VIEWS'
            : 'SCRUB TO ENTER REPLAY'}
        </span>
      </div>

      {selectedMarker && (
        <div className={styles.eventInspector}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <StatusBadge tone="accent">{selectedMarker.event.toUpperCase()}</StatusBadge>
            <Button onClick={() => setSelectedMarker(null)}>Close</Button>
          </div>
          <pre className={styles.eventPre}>
            {JSON.stringify(selectedMarker, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
};

