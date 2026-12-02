import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/Button";
import { EMPTY_GRAPH_FILTERS, filterGraphNodes, GRAPH_STATUS_ORDER, type GraphFilters } from "@/lib/graphLayout";

interface ListNode {
  id: number | string;
  label: string;
  status?: string;
}

interface GraphProjectListProps {
  data: { nodes: ListNode[] };
  onSelect: (id: string) => void;
  selectedId?: string | null;
  selectedAction?: ReactNode;
  filters?: GraphFilters;
  onFiltersChange?: (filters: GraphFilters) => void;
}

export function GraphProjectList({
  data, onSelect, selectedId, selectedAction, filters, onFiltersChange,
}: GraphProjectListProps) {
  const [localFilters, setLocalFilters] = useState(EMPTY_GRAPH_FILTERS);
  const [localSelection, setLocalSelection] = useState<string | null>(null);
  const current = filters ?? localFilters;
  const setFilters = onFiltersChange ?? setLocalFilters;
  const selection = selectedId === undefined ? localSelection : selectedId;
  const visibleNodes = filterGraphNodes(data.nodes, current);
  const selected = visibleNodes.find(({ id }) => String(id) === selection);

  return (
    <section aria-label="Project list" className="min-w-0 space-y-3 rounded-lg border border-border p-3 text-sm">
      <h3 className="font-semibold">Project list</h3>
      <div className="grid gap-2">
        <label className="grid gap-1">
          Search projects
          <input
            type="search"
            value={current.search}
            onChange={(event) => setFilters({ ...current, search: event.target.value })}
            className="min-w-0 rounded-md border border-border bg-surface-alt px-2 py-1.5"
          />
        </label>
        <label className="grid gap-1">
          Project status
          <select
            value={current.status}
            onChange={({ currentTarget }) => {
              const status = GRAPH_STATUS_ORDER.find((item) => item === currentTarget.value) ?? "all";
              setFilters({ ...current, status });
            }}
            className="rounded-md border border-border bg-surface-alt px-2 py-1.5 capitalize"
          >
            <option value="all">All</option>
            {GRAPH_STATUS_ORDER.map((status) => <option key={status} value={status}>{status}</option>)}
          </select>
        </label>
      </div>
      {selected && (
        <section aria-label="Selected node details" className="space-y-1 rounded-md bg-surface-alt p-2">
          <p className="font-semibold [overflow-wrap:anywhere]">{selected.label || "Untitled node"}</p>
          {selected.status && <p className="capitalize text-fg-soft">{selected.status}</p>}
          {selectedAction}
        </section>
      )}
      {visibleNodes.length > 0 ? (
        <ul className="max-h-60 space-y-1 overflow-y-auto">
          {visibleNodes.map(({ id, label }) => (
            <li key={id}>
              <button
                type="button"
                aria-pressed={String(id) === selection}
                onClick={() => {
                  if (selectedId === undefined) setLocalSelection(String(id));
                  onSelect(String(id));
                }}
                className="w-full rounded-md px-2 py-1.5 text-left [overflow-wrap:anywhere] hover:bg-surface-alt aria-pressed:bg-surface-alt aria-pressed:font-semibold"
              >
                {label || "Untitled node"}
              </button>
            </li>
          ))}
        </ul>
      ) : <p className="text-fg-soft">{data.nodes.length ? "No matching nodes." : "No nodes to display."}</p>}
      {(current.search || current.status !== "all") && (
        <Button size="sm" variant="outline" onClick={() => setFilters(EMPTY_GRAPH_FILTERS)}>Clear filters</Button>
      )}
    </section>
  );
}
