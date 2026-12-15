import { useEffect, useState } from "react";

export default function ActiveStage({
  label,
  since,
  totalSince,
}: {
  label: string;
  since?: number;
  totalSince?: number;
}) {
  const [started] = useState(Date.now);
  const [now, setNow] = useState(started);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const elapsed = (from: number) => {
    const seconds = Math.max(0, Math.floor((now - from) / 1000));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  };
  return (
    <div className="active-stage">
      <span className="spinner" aria-hidden="true" />
      <strong role="status">{label}</strong>
      <span>Czas w etapie {elapsed(since ?? started)}</span>
      {totalSince !== undefined && (
        <span>Łączny czas zadania {elapsed(totalSince)}</span>
      )}
    </div>
  );
}
