import type { CSSProperties, ReactNode } from "react";
import "./skeleton.css";

export interface SkeletonProps {
  /** Any CSS length; the block fills its line by default. */
  readonly width?: string;
  readonly height?: string;
  readonly className?: string;
}

/**
 * A placeholder block in the shape of what is loading. It is hidden from assistive technology:
 * the surrounding `SkeletonStatus` says, once, what is loading.
 */
export function Skeleton({ width, height, className }: SkeletonProps) {
  const style: CSSProperties = {};
  if (width !== undefined) style.width = width;
  if (height !== undefined) style.height = height;
  return (
    <span
      className={className === undefined ? "skeleton" : `skeleton ${className}`}
      style={style}
      aria-hidden="true"
    />
  );
}

/** Several lines of text, the last one shorter, as a paragraph does. */
export function SkeletonLines({ lines = 3 }: { readonly lines?: number }) {
  return (
    <span className="skeleton-lines" aria-hidden="true">
      {Array.from({ length: lines }, (_, index) => (
        <Skeleton key={index} width={index === lines - 1 && lines > 1 ? "62%" : "100%"} />
      ))}
    </span>
  );
}

/**
 * The live region around a loading area: screen readers hear the label once, sighted people
 * see the placeholders. The label stays in the page (visually hidden) so it can be found.
 */
export function SkeletonStatus({
  label,
  children,
  className,
}: {
  readonly label: string;
  readonly children: ReactNode;
  readonly className?: string;
}) {
  return (
    // No aria-busy here: a busy region may silence the very label it holds.
    <div className={className}>
      <output className="sr-only">{label}</output>
      {children}
    </div>
  );
}

/** A whole screen loading: a heading, a lead and a grid of cards. */
export function SkeletonPage({
  label,
  cards = 4,
}: {
  readonly label: string;
  readonly cards?: number;
}) {
  return (
    <SkeletonStatus label={label} className="skeleton-page">
      <Skeleton className="skeleton-title" width="min(320px, 70%)" />
      <Skeleton width="min(520px, 90%)" />
      <div className="skeleton-grid">
        {Array.from({ length: cards }, (_, index) => (
          <div key={index} className="skeleton-card" aria-hidden="true">
            <Skeleton width="45%" height="18px" />
            <Skeleton className="skeleton-figure" width="60%" />
            <SkeletonLines lines={3} />
          </div>
        ))}
      </div>
    </SkeletonStatus>
  );
}

/** The side menu loading: a few entries in the place of the real ones. */
export function SkeletonNav() {
  return (
    <div className="skeleton-nav" aria-hidden="true">
      {Array.from({ length: 6 }, (_, index) => (
        <Skeleton
          key={index}
          height="20px"
          width={index === 0 ? "70%" : `${(85 - index * 6).toString()}%`}
        />
      ))}
    </div>
  );
}
