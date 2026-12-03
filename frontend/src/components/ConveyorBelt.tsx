import React, { useEffect, useRef } from 'react';
import { motion } from 'framer-motion';
import { arrroApi } from '../api/client';
import type { DataSourceMode, TaskState } from '../types/arrro';
import { EmptyState, StatusBadge } from './ui/Primitives';
import styles from './ConveyorBelt.module.css';

interface ConveyorBeltProps {
  tasks: Record<string, TaskState>;
  taskOrder: string[];
  selectedTaskId: string | null;
  onSelectTask: (taskId: string) => void;
  mode: DataSourceMode;
  apiBaseUrl: string;
  preferSampleAssets?: boolean;
}

function shortTaskLabel(photoId: string): string {
  // e.g. "belt-0004-003" -> "#0004 · 003"
  const m = /^belt-(\d+)-(.+)$/.exec(photoId);
  if (m) return `#${m[1]} · ${m[2]}`;
  return photoId;
}

export const ConveyorBelt: React.FC<ConveyorBeltProps> = ({
  tasks,
  taskOrder,
  selectedTaskId,
  onSelectTask,
  mode,
  apiBaseUrl,
  preferSampleAssets = false,
}) => {
  const railRef = useRef<HTMLDivElement | null>(null);
  const orderedTasks = taskOrder.map((id) => tasks[id]).filter(Boolean);

  // Auto-scroll toward newest items as they arrive on the belt
  useEffect(() => {
    const el = railRef.current;
    if (el && orderedTasks.length > 0) {
      el.scrollTo({ left: el.scrollWidth, behavior: 'smooth' });
    }
  }, [orderedTasks.length]);

  const completedCount = orderedTasks.filter((t) => t.status === 'completed').length;
  const metCount = orderedTasks.filter(
    (t) => t.status === 'completed' && t.deadlineMet === true,
  ).length;
  const missedCount = completedCount - metCount;
  const defectCount = orderedTasks.filter((t) => t.defectivePred === true).length;
  const mismatchCount = orderedTasks.filter((t) => t.predictionCorrect === false).length;

  return (
    <div className={styles.container}>
      <div className={styles.trackFrame}>
        {orderedTasks.length === 0 ? (
          <EmptyState message="Conveyor belt is idle. Start an experiment or select Sample Run to release MVTec bottle parts." />
        ) : (
          <>
            <div className={styles.beltRail} ref={railRef}>
              {orderedTasks.map((task) => {
                const imgUrl = arrroApi.getImageUrl(
                  task.imagePath ?? task.thumbnailRef,
                  mode,
                  apiBaseUrl,
                  preferSampleAssets,
                );
                const isSelected = task.photoId === selectedTaskId;
                const isScanning =
                  task.status === 'assigned' || task.status === 'executing';
                const isLate = task.deadlineMet === false;

                return (
                  <motion.button
                    key={task.photoId}
                    type="button"
                    layout
                    initial={{ opacity: 0, x: -16 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.2 }}
                    onClick={() => onSelectTask(task.photoId)}
                    className={`${styles.card} ${
                      isSelected ? styles.cardSelected : ''
                    } ${isLate ? styles.cardLate : ''}`}
                    title={`${task.photoId} (${task.imagePath ?? 'no image'})`}
                  >
                    <div className={styles.thumbWrap}>
                      {imgUrl ? (
                        <img
                          src={imgUrl}
                          alt={`Bottle ${task.photoId}`}
                          className={styles.thumb}
                          loading="lazy"
                        />
                      ) : (
                        <span className={styles.thumbFallback}>NO IMG</span>
                      )}
                      {isScanning && (
                        <motion.div
                          className={styles.scanLine}
                          animate={{ top: ['0%', '95%', '0%'] }}
                          transition={{
                            duration: 0.9,
                            repeat: Infinity,
                            ease: 'linear',
                          }}
                        />
                      )}
                    </div>

                    <div className={styles.taskId}>
                      {shortTaskLabel(task.photoId)}
                    </div>

                    <div className={styles.row}>
                      <StatusBadge
                        tone={
                          task.status === 'completed'
                            ? task.deadlineMet
                              ? 'healthy'
                              : 'fault'
                            : task.status === 'assigned' || task.status === 'executing'
                              ? 'accent'
                              : 'neutral'
                        }
                      >
                        {task.status.toUpperCase()}
                      </StatusBadge>
                      <span
                        className={`${styles.nodeChip} ${
                          task.chosenNode ? styles.nodeChipAssigned : ''
                        }`}
                      >
                        {task.chosenNode ? `→ ${task.chosenNode}` : 'QUEUE'}
                      </span>
                    </div>

                    <div className={styles.outcomeRow}>
                      {task.status === 'completed' ? (
                        <>
                          {task.defectivePred === true ? (
                            <span className={`${styles.verdictPill} ${styles.verdictDefect}`}>
                              ✕ DEFECT
                            </span>
                          ) : task.defectivePred === false ? (
                            <span className={`${styles.verdictPill} ${styles.verdictPass}`}>
                              ✓ PASS
                            </span>
                          ) : (
                            <span className={styles.verdictPill}>DONE</span>
                          )}
                          {task.predictionCorrect === false ? (
                            <span
                              className={styles.mismatchTag}
                              title={`Predicted ${
                                task.defectivePred ? 'DEFECT' : 'PASS'
                              }, true label: ${task.trueLabel ?? 'unknown'}`}
                            >
                              ≠ MISS
                            </span>
                          ) : task.actualTimeMs !== null ? (
                            <span className="mono" style={{ fontSize: 10, color: 'var(--color-text-2)' }}>
                              {task.actualTimeMs.toFixed(0)}ms
                            </span>
                          ) : null}
                        </>
                      ) : (
                        <span
                          className="mono"
                          style={{ fontSize: 10, color: 'var(--color-text-2)' }}
                        >
                          budget {task.durationMs ?? '—'}ms
                        </span>
                      )}
                    </div>
                  </motion.button>
                );
              })}
            </div>
            <div className={styles.beltRuler} aria-hidden="true" />
          </>
        )}
      </div>

      <div className={styles.legend}>
        <div className={styles.legendItems}>
          <span>PARTS: {orderedTasks.length}</span>
          <span>DONE: {completedCount}</span>
          <span>DEADLINE MET: {completedCount > 0 ? `${metCount}/${completedCount}` : '—'}</span>
          <span>MISSED: {completedCount > 0 ? missedCount : '—'}</span>
          <span>DEFECT PRED: {defectCount}</span>
          <span>PRED MISMATCH: {mismatchCount}</span>
        </div>
        <span className="mono" style={{ fontSize: 10 }}>
          MVTec AD Bottle Feed · PASS/DEFECT from defective_pred
        </span>
      </div>
    </div>
  );
};

