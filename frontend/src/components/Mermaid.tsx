import { useEffect, useRef, useState } from "react";
import mermaid from "mermaid";
import { useTheme } from "@/components/ThemeProvider";
import { Button } from "@/components/ui/Button";

let renderSequence = 0;
const MIN_ZOOM = 0.25;
const MAX_ZOOM = 2;
const ZOOM_STEP = 0.25;

interface MermaidProps {
  chart: string;
  id?: string;
}

interface Dimensions {
  width: number;
  height: number;
}

type RenderResult =
  | { svg: string; dimensions: Dimensions | null }
  | { error: string };

function positiveDimensions(width: number, height: number): Dimensions | null {
  return Number.isFinite(width) && width > 0 && Number.isFinite(height) && height > 0
    ? { width, height }
    : null;
}

function svgDimensions(markup: string): Dimensions | null {
  // Use the HTML parser because Mermaid can include HTML labels inside foreignObject.
  const template = document.createElement("template");
  template.innerHTML = markup;
  const svg = template.content.querySelector("svg");
  if (!svg) return null;

  const viewBox = svg.getAttribute("viewBox")?.trim().split(/[\s,]+/).map(Number);
  if (viewBox?.length === 4 && viewBox.every(Number.isFinite)) {
    const dimensions = positiveDimensions(viewBox[2], viewBox[3]);
    if (dimensions) return dimensions;
  }

  const width = Number(svg.getAttribute("width")?.trim().replace(/px$/i, ""));
  const height = Number(svg.getAttribute("height")?.trim().replace(/px$/i, ""));
  return positiveDimensions(width, height);
}

export function Mermaid({ chart, id }: MermaidProps) {
  const viewport = useRef<HTMLDivElement>(null);
  const { themeMode } = useTheme();
  const [result, setResult] = useState<RenderResult | null>(null);
  const [zoomMode, setZoomMode] = useState<number | "fit">(1);
  const [available, setAvailable] = useState<Dimensions | null>(null);
  const dimensions = result && "svg" in result ? result.dimensions : null;

  useEffect(() => {
    let cancelled = false;
    setResult(null);
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: themeMode === "dark" ? "dark" : "default",
    });
    // Mermaid uses this ID in the document while rendering. It must be unique
    // even if another render with the same caller-provided ID is still pending.
    const renderId = `mermaid-${id?.replace(/[^\w-]/g, "-") ?? "diagram"}-${++renderSequence}`;
    mermaid.render(renderId, chart).then(({ svg }) => {
      if (!cancelled) setResult({ svg, dimensions: svgDimensions(svg) });
    }).catch((error: unknown) => {
      if (!cancelled) setResult({ error: String(error) });
    });
    return () => { cancelled = true; };
  }, [chart, id, themeMode]);

  useEffect(() => {
    const element = viewport.current;
    if (zoomMode !== "fit" || !element) return;
    const measure = () => {
      const next = positiveDimensions(element.clientWidth, element.clientHeight);
      if (next) {
        setAvailable((last) => last?.width === next.width && last.height === next.height ? last : next);
      }
    };
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [zoomMode]);

  const zoom = zoomMode === "fit"
    ? (dimensions && available ? Math.min(1, available.width / dimensions.width, available.height / dimensions.height) : 1)
    : zoomMode;

  function changeZoom(direction: number) {
    const steps = zoom / ZOOM_STEP;
    const step = direction > 0 ? Math.floor(steps) + 1 : Math.ceil(steps) - 1;
    setZoomMode(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, step * ZOOM_STEP)));
  }

  return (
    <div className="min-w-0 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" onClick={() => changeZoom(1)} disabled={!dimensions || zoom >= MAX_ZOOM}>Zoom in</Button>
        <Button size="sm" variant="outline" onClick={() => changeZoom(-1)} disabled={!dimensions || zoom <= MIN_ZOOM}>Zoom out</Button>
        <Button size="sm" variant="outline" onClick={() => setZoomMode("fit")} disabled={!dimensions}>Fit diagram</Button>
        <Button size="sm" variant="outline" onClick={() => setZoomMode(1)} disabled={!dimensions}>Actual size</Button>
        <span className="text-sm tabular-nums text-fg-soft" aria-label="Mermaid zoom">{Math.round(zoom * 100)}%</span>
      </div>
      {dimensions && zoom * 16 < 12 && (
        <p className="text-sm text-fg-soft">Use Actual size or Zoom in to read small labels.</p>
      )}
      <div ref={viewport} role="region" aria-label="Mermaid diagram viewport" tabIndex={0} className="mermaid-viewport">
        {!result && <p role="status" className="p-3 text-sm text-fg-soft">Rendering diagram…</p>}
        {result && "svg" in result && (
          <div
            className={dimensions ? "mermaid-graphic" : undefined}
            style={dimensions ? { width: dimensions.width * zoom, height: dimensions.height * zoom } : undefined}
            dangerouslySetInnerHTML={{ __html: result.svg }}
          />
        )}
        {result && "error" in result && (
          <pre role="alert" className="whitespace-pre-wrap [overflow-wrap:anywhere] p-3 text-sm text-danger">{result.error}</pre>
        )}
      </div>
    </div>
  );
}
