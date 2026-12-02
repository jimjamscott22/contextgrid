import { useEffect, useRef } from "react";
import { MiniMap, type MiniMapProps, useReactFlow, useStore } from "reactflow";
import { Button } from "@/components/ui/Button";

// Fit can go below the manual zoom floor for an unusually tall status column.
const fitOptions = { padding: 0.15, minZoom: 0, maxZoom: 1 };
const LABEL_SIZE = 14;

export function GraphViewportControls({
  fitKey, selectedId,
}: {
  fitKey: string;
  selectedId?: string | null;
}) {
  const flow = useReactFlow();
  // React Flow v11 can retain handle bounds while replacing a node whose
  // width and height still need measuring after a filter or reset.
  const nodesReady = useStore(({ nodeInternals }) =>
    nodeInternals.size > 0 && [...nodeInternals.values()].every(({ width, height }) => Boolean(width && height)),
  );
  const hasSpace = useStore(({ width, height }) => width > 0 && height > 0);
  const zoom = useStore(({ transform }) => transform[2]);
  const lastFit = useRef<string>();
  const ready = flow.viewportInitialized && nodesReady && hasSpace;

  useEffect(() => {
    if (!ready || lastFit.current === fitKey) return;
    const frame = requestAnimationFrame(() => {
      if (flow.fitView(fitOptions)) lastFit.current = fitKey;
    });
    return () => cancelAnimationFrame(frame);
  }, [ready, fitKey, flow]);

  function showReadableView() {
    const node = (selectedId ? flow.getNode(selectedId) : undefined) ?? flow.getNodes()[0];
    if (!node) return;
    flow.setCenter(
      node.position.x + (node.width ?? 0) / 2,
      node.position.y + (node.height ?? 0) / 2,
      { zoom: 1 },
    );
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" disabled={!ready} onClick={() => flow.fitView(fitOptions)}>Fit</Button>
        <Button variant="outline" size="sm" disabled={!ready} onClick={showReadableView}>Readable view</Button>
        <span className="text-sm tabular-nums text-fg-soft" aria-label="Canvas zoom">{Math.round(zoom * 100)}%</span>
      </div>
      {nodesReady && LABEL_SIZE * zoom < 12 && (
        <p className="text-sm text-fg-soft">Use Readable view or the project list to read small labels.</p>
      )}
    </div>
  );
}

export function GraphMiniMap(props: MiniMapProps) {
  const atReadingScale = useStore(({ transform }) => transform[2] >= 1);
  // The minimap overlays the canvas. Keep fitted project bounds unobscured.
  return atReadingScale ? <MiniMap {...props} className="diagram-minimap" /> : null;
}
