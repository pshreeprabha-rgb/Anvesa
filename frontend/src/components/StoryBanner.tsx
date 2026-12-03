import React, { useState } from 'react';
import type { StoryCaption, ViewRole } from '../types/arrro';
import { Button, StatusBadge } from './ui/Primitives';
import styles from './StoryBanner.module.css';

interface StoryBannerProps {
  captions: StoryCaption[];
  enabled: boolean;
  onToggleEnabled: () => void;
  viewRole: ViewRole;
  onHighlight?: (nodeId: string | null, taskId: string | null) => void;
}

function formatTime(tsMs: number): string {
  const d = new Date(tsMs);
  return `${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')}:${String(d.getUTCSeconds()).padStart(2, '0')}`;
}

export const StoryBanner: React.FC<StoryBannerProps> = ({
  captions,
  enabled,
  onToggleEnabled,
  viewRole,
  onHighlight,
}) => {
  const [expanded, setExpanded] = useState(false);

  // Ground Rule 4: Hide inspector-only fault narration when in Scheduler view
  const visibleCaptions =
    viewRole === 'inspector'
      ? captions
      : captions.filter((c) => !c.inspectorOnly);

  const latest =
    visibleCaptions.length > 0 ? visibleCaptions[visibleCaptions.length - 1] : null;

  return (
    <div>
      <div className={styles.banner}>
        <div className={styles.left}>
          <span className={styles.tag}>STORY</span>
          {!enabled ? (
            <span className={`${styles.caption} ${styles.muted}`}>
              Narration paused — toggle Story ON to follow event captions.
            </span>
          ) : latest ? (
            <>
              <StatusBadge tone={latest.tone}>
                {latest.relatedNodeId ?? latest.relatedTaskId ?? 'SYSTEM'}
              </StatusBadge>
              <span
                className={styles.caption}
                title={latest.text}
                onClick={() =>
                  onHighlight?.(latest.relatedNodeId, latest.relatedTaskId)
                }
                style={{ cursor: onHighlight ? 'pointer' : 'default' }}
              >
                {latest.text}
              </span>
            </>
          ) : (
            <span className={`${styles.caption} ${styles.muted}`}>
              No events recorded yet. Start an experiment or load sample run.
            </span>
          )}
        </div>

        <div className={styles.actions}>
          {enabled && visibleCaptions.length > 1 && (
            <Button onClick={() => setExpanded((v) => !v)}>
              {expanded ? 'Hide log' : `Log (${visibleCaptions.length})`}
            </Button>
          )}
          <Button
            variant={enabled ? 'active' : 'default'}
            onClick={onToggleEnabled}
            aria-pressed={enabled}
          >
            {enabled ? 'Story: ON' : 'Story: OFF'}
          </Button>
        </div>
      </div>

      {enabled && expanded && visibleCaptions.length > 0 && (
        <div className={styles.historyPopover}>
          {[...visibleCaptions].reverse().map((cap) => (
            <div
              key={cap.id}
              className={styles.historyRow}
              onClick={() => onHighlight?.(cap.relatedNodeId, cap.relatedTaskId)}
            >
              <span className={styles.historyTs}>{formatTime(cap.ts_ms)}</span>
              <StatusBadge tone={cap.tone}>
                {cap.relatedNodeId ?? cap.relatedTaskId ?? 'SYS'}
              </StatusBadge>
              <span>{cap.text}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

