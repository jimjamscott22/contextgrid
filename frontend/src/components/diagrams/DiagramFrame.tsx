import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/Button";

export function DiagramFrame({ title, children }: { title: string; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  const titleId = useId();
  const [expanded, setExpanded] = useState(false);
  const [error, setError] = useState(false);
  const supported = document.fullscreenEnabled && typeof HTMLElement.prototype.requestFullscreen === "function";

  useEffect(() => {
    if (!supported) return;
    const sync = () => setExpanded(document.fullscreenElement === ref.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, [supported]);

  async function toggleFullscreen() {
    if (!ref.current) return;
    setError(false);
    try {
      if (document.fullscreenElement === ref.current) await document.exitFullscreen();
      else await ref.current.requestFullscreen();
    } catch {
      setError(true);
    }
  }

  return (
    <section
      aria-labelledby={titleId}
      ref={ref}
      className="diagram-frame min-w-0 space-y-3 rounded-lg border border-border bg-surface p-3 sm:p-4"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-lg font-semibold">{title}</h2>
        {supported && (
          <Button variant="outline" size="sm" onClick={() => void toggleFullscreen()}>
            {expanded ? "Exit fullscreen" : "Expand"}
          </Button>
        )}
      </header>
      {error && <p role="alert" className="text-sm text-danger">Could not change fullscreen mode. The diagram is still available here.</p>}
      {children}
    </section>
  );
}
