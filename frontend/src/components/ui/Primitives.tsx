import React from 'react';
import styles from './Primitives.module.css';

export type Tone = 'neutral' | 'accent' | 'healthy' | 'warning' | 'fault' | 'info';

const TONE_SYMBOLS: Record<Tone, string> = {
  neutral: '○',
  accent: '◆',
  healthy: '✓',
  warning: '▲',
  fault: '✕',
  info: '▪',
};

interface PanelProps {
  title: string;
  index?: string;
  meta?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}

export const Panel: React.FC<PanelProps> = ({
  title,
  index,
  meta,
  children,
  className = '',
  bodyClassName = '',
}) => (
  <section className={`${styles.panel} ${className}`}>
    <header className={styles.panelHeader}>
      <div className={styles.panelTitleGroup}>
        {index && <span className={styles.panelIndex}>{index}</span>}
        <h2 className={styles.panelTitle}>{title}</h2>
      </div>
      {meta && <div className={styles.panelMeta}>{meta}</div>}
    </header>
    <div className={`${styles.panelBody} ${bodyClassName}`}>{children}</div>
  </section>
);

interface StatusBadgeProps {
  tone?: Tone;
  symbol?: string;
  children: React.ReactNode;
  title?: string;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({
  tone = 'neutral',
  symbol,
  children,
  title,
}) => (
  <span className={`${styles.badge} ${styles[`badge_${tone}`]}`} title={title}>
    <span className={styles.badgeSymbol} aria-hidden="true">
      {symbol ?? TONE_SYMBOLS[tone]}
    </span>
    <span>{children}</span>
  </span>
);

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'default' | 'primary' | 'danger' | 'active';
}

export const Button: React.FC<ButtonProps> = ({
  variant = 'default',
  className = '',
  children,
  ...rest
}) => {
  const variantClass =
    variant === 'primary'
      ? styles.btn_primary
      : variant === 'danger'
        ? styles.btn_danger
        : variant === 'active'
          ? styles.btn_active
          : '';
  return (
    <button className={`${styles.btn} ${variantClass} ${className}`} {...rest}>
      {children}
    </button>
  );
};

interface KeyValueProps {
  label: string;
  value: React.ReactNode;
}

export const KeyValue: React.FC<KeyValueProps> = ({ label, value }) => (
  <div className={styles.kvRow}>
    <span className={styles.kvLabel}>{label}</span>
    <span className={styles.kvValue}>{value}</span>
  </div>
);

export const EmptyState: React.FC<{ message: string }> = ({ message }) => (
  <div className={styles.emptyState}>{message}</div>
);

