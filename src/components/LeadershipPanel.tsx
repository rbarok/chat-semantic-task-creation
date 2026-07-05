import type { ReactNode } from "react";

type LeadershipPanelProps = {
  enabled: boolean;
  message: string;
  title?: string;
  className?: string;
  children: ReactNode;
};

export function LeadershipPanel({
  enabled,
  message,
  title,
  className = "panel panel--muted",
  children,
}: LeadershipPanelProps) {
  if (!enabled) {
    return (
      <div className={className}>
        {title ? <h2>{title}</h2> : null}
        <p className={title ? undefined : "panel__lead"}>{message}</p>
      </div>
    );
  }

  return <>{children}</>;
}
