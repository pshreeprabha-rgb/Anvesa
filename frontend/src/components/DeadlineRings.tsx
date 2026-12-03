import React from 'react';
import type { TaskState } from '../types/arrro';
import { EmptyState, StatusBadge, type Tone } from './ui/Primitives';
import styles from './DeadlineRings.module.css';

interface DeadlineRingsProps {
  tasks: Record<string, TaskState>;
  taskOrder: string[];
  clockMs: number | null;
  selectedTaskId: string | null;
  onSelectTask: (taskId: string) => void;
}

export const DeadlineRings: React.FC<DeadlineRingsProps> = ({
  tasks,
  taskOrder,
  clockMs,
  selectedTaskId,
  onSelectTask,
}) => {
  const recentIds = taskOrder.slice(-8).reverse();
  if (recentIds.length === 0) {
    return (
      <EmptyState message="Deadline rings will appear once tasks are released on the belt." />
    );
  }

  const size = 56;
  const r = 22;
  const c = 2 * Math.PI * r;

  return (
    <div className={styles.grid}>
      {recentIds.map((id) => {
        const task = tasks[id];
        if (!task) return null;

        const budget = Math.max(1, task.deadlineMs - task.arrivalMs);
        const refClock =
          task.status === 'completed' && task.finishMs !== null
            ? task.finishMs
            : (clockMs ?? task.arrivalMs);

        const elapsed = Math.max(0, refClock - task.arrivalMs);
        const remaining = task.deadlineMs - refClock;
        const progress = Math.max(0, Math.min(1, elapsed / budget));
        const dash = progress * c;

        let tone: Tone = 'accent';
        let stroke = 'var(--color-accent)';
        let stateText = 'IN FLIGHT';
        let centerText = `${Math.max(0, Math.round(remaining))}ms`;

        if (task.status === 'completed') {
          if (task.deadlineMet === true) {
            tone = 'healthy';
            stroke = 'var(--color-healthy)';
            stateText = 'MET';
            centerText =
              task.actualTimeMs !== null
                ? `${Math.round(task.actualTimeMs)}ms`
                : `${Math.round(elapsed)}ms`;
          } else {
            tone = 'fault';
            stroke = 'var(--color-fault)';
            stateText = 'MISSED';
            centerText =
              task.actualTimeMs !== null
                ? `${Math.round(task.actualTimeMs)}ms`
                : `${Math.round(elapsed)}ms`;
          }
        } else if (remaining <= 0) {
          tone = 'fault';
          stroke = 'var(--color-fault)';
          stateText = 'OVERDUE';
          centerText = `${Math.round(remaining)}ms`;
        } else if (remaining / budget <= 0.25) {
          tone = 'warning';
          stroke = 'var(--color-warning)';
          stateText = 'TIGHT';
        } else if (task.status === 'received') {
          tone = 'neutral';
          stroke = 'var(--color-info)';
          stateText = 'PENDING';
        }

        const isSelected = task.photoId === selectedTaskId;
        const isMissed = stateText === 'MISSED' || stateText === 'OVERDUE';

        return (
          <button
            key={task.photoId}
            type="button"
            onClick={() => onSelectTask(task.photoId)}
            className={`${styles.ringCard} ${
              isSelected ? styles.ringCardSelected : ''
            } ${isMissed ? styles.ringCardMissed : ''}`}
          >
            <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
              <circle
                cx={size / 2}
                cy={size / 2}
                r={r}
                fill="none"
                stroke="var(--color-panel)"
                strokeWidth="5"
              />
              <circle
                cx={size / 2}
                cy={size / 2}
                r={r}
                fill="none"
                stroke={stroke}
                strokeWidth="5"
                strokeDasharray={`${dash} ${c}`}
                transform={`rotate(-90 ${size / 2} ${size / 2})`}
              />
              <text
                x={size / 2}
                y={size / 2 + 1}
                textAnchor="middle"
                dominantBaseline="middle"
                fill="var(--color-text)"
                fontSize="10"
                fontFamily="var(--font-mono)"
                fontWeight="600"
              >
                {centerText}
              </text>
            </svg>
            <span className={styles.taskLabel} title={task.photoId}>
              {task.photoId.replace(/^belt-/, '#')}
            </span>
            <StatusBadge tone={tone}>{stateText}</StatusBadge>
            <span className={styles.subLabel}>
              {`budget ${budget}ms${task.chosenNode ? ` · ${task.chosenNode}` : ''}`}
            </span>
          </button>
        );
      })}
    </div>
  );
};

