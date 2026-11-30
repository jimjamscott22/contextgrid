import { useState, useCallback, useMemo, useEffect, useRef } from "react";
import ReactFlow, {
  Background,
  Controls,
  useNodesState,
  useEdgesState,
  addEdge,
  type Connection,
  type Edge,
  ReactFlowProvider,
  useReactFlow,
  type Node,
  MarkerType,
} from "reactflow";
import { Plus, RotateCcw, Save, Palette, Type } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { EditableNode, PRESET_COLORS, type CustomNodeData } from "./EditableNode";
import { useTheme } from "@/components/ThemeProvider";
import type { GraphData } from "@/lib/api/types";
import { relationshipEdge, restoreLegacyRelationshipLabels } from "@/lib/graphEdges";
import { EMPTY_GRAPH_FILTERS, filterGraphNodes, layoutGraphNodes } from "@/lib/graphLayout";
import { DiagramFrame } from "@/components/diagrams/DiagramFrame";
import { GraphProjectList } from "@/components/diagrams/GraphProjectList";
import { GraphMiniMap, GraphViewportControls } from "@/components/diagrams/GraphViewportControls";

import { MINDMAP_STORAGE_KEY, parseMindmapSnapshot, serializeMindmapSnapshot } from "@/lib/mindmapStorage";

const nodeTypes = {
  editableNode: EditableNode,
};

interface InteractiveMindmapProps {
  initialData?: GraphData;
}

export function InteractiveMindmap(props: InteractiveMindmapProps) {
  return <ReactFlowProvider><MindmapEditor {...props} /></ReactFlowProvider>;
}

function MindmapEditor({ initialData }: InteractiveMindmapProps) {
  const { themeMode } = useTheme();
  const [nodes, setNodes, onNodesChange] = useNodesState<CustomNodeData>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const viewport = useRef<HTMLDivElement>(null);
  const { getViewport } = useReactFlow();
  const [filters, setFilters] = useState(EMPTY_GRAPH_FILTERS);
  const [resetCount, setResetCount] = useState(0);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const initialized = useRef(false);
  const [storageError, setStorageError] = useState<string | null>(null);
  const [isSaved, setIsSaved] = useState(false);

  useEffect(() => {
    if (!isSaved) return;
    const timeout = window.setTimeout(() => setIsSaved(false), 2000);
    return () => window.clearTimeout(timeout);
  }, [isSaved]);

  const buildInitialElements = useCallback(() => {
    const rawNodes = initialData?.nodes || [];
    const rawEdges = initialData?.edges || [];

    if (rawNodes.length === 0) {
      // Default fallback workspace mindmap
      const hubNode: Node<CustomNodeData> = {
        id: "hub-1",
        type: "editableNode",
        position: { x: 400, y: 300 },
        data: {
          label: "ContextGrid Workspace",
          isHub: true,
          nodeType: "hub",
          bgColor: "#1E40AF",
          borderColor: "#3B82F6",
          textColor: "#FFFFFF",
        },
      };

      const defaultNodes: Node<CustomNodeData>[] = [
        hubNode,
        {
          id: "node-active",
          type: "editableNode",
          position: { x: 400, y: 120 },
          data: {
            label: "Active Projects",
            status: "active",
            bgColor: "#DCFCE7",
            borderColor: "#22C55E",
            textColor: "#166534",
          },
        },
        {
          id: "node-ideas",
          type: "editableNode",
          position: { x: 620, y: 300 },
          data: {
            label: "Idea Backlog",
            status: "idea",
            bgColor: "#FEF08A",
            borderColor: "#EAB308",
            textColor: "#854D0E",
          },
        },
        {
          id: "node-paused",
          type: "editableNode",
          position: { x: 400, y: 480 },
          data: {
            label: "Paused Tasks",
            status: "paused",
            bgColor: "#F3E8FF",
            borderColor: "#A855F7",
            textColor: "#6B21A8",
          },
        },
        {
          id: "node-archived",
          type: "editableNode",
          position: { x: 180, y: 300 },
          data: {
            label: "Archived Notes",
            status: "archived",
            bgColor: "#F1F5F9",
            borderColor: "#64748B",
            textColor: "#334155",
          },
        },
      ];

      const defaultEdges: Edge[] = [
        { id: "e-hub-active", source: "hub-1", target: "node-active", markerEnd: { type: MarkerType.ArrowClosed } },
        { id: "e-hub-ideas", source: "hub-1", target: "node-ideas", markerEnd: { type: MarkerType.ArrowClosed } },
        { id: "e-hub-paused", source: "hub-1", target: "node-paused", markerEnd: { type: MarkerType.ArrowClosed } },
        { id: "e-hub-archived", source: "hub-1", target: "node-archived", markerEnd: { type: MarkerType.ArrowClosed } },
      ];

      return { initialNodes: defaultNodes, initialEdges: defaultEdges };
    }

    const positions = layoutGraphNodes(rawNodes);
    const initialNodes: Node<CustomNodeData>[] = rawNodes.map((node) => {
      const id = String(node.id);
      const presetByStatus = { idea: 0, active: 1, paused: 2, archived: 5 };
      const preset = PRESET_COLORS[presetByStatus[node.status]];
      return {
        id,
        type: "editableNode",
        position: positions.get(id)!,
        data: {
          label: node.label,
          status: node.status,
          nodeType: "project",
          bgColor: preset.bg,
          borderColor: preset.border,
          textColor: preset.text,
        },
      };
    });

    const initialEdges = rawEdges.map(relationshipEdge);

    return { initialNodes, initialEdges };
  }, [initialData]);

  // Handle label change callback
  const handleLabelChange = useCallback((id: string, newLabel: string) => {
    setNodes((nds) =>
      nds.map((node) => {
        if (node.id === id) {
          return {
            ...node,
            data: {
              ...node.data,
              label: newLabel,
            },
          };
        }
        return node;
      })
    );
  }, [setNodes]);

  // Handle color change callback
  const handleColorChange = useCallback(
    (id: string, bgColor: string, borderColor: string, textColor: string) => {
      setNodes((nds) =>
        nds.map((node) => {
          if (node.id === id) {
            return {
              ...node,
              data: {
                ...node.data,
                bgColor,
                borderColor,
                textColor,
              },
            };
          }
          return node;
        })
      );
    },
    [setNodes]
  );

  const removeNodeConnections = useCallback((ids: Set<string>) => {
    setEdges((current) => current.filter(({ source, target }) => !ids.has(source) && !ids.has(target)));
    setSelectedNodeId((selected) => selected !== null && ids.has(selected) ? null : selected);
  }, [setEdges]);

  const handleDeleteNode = useCallback((id: string) => {
    setNodes((current) => current.filter((node) => node.id !== id));
    removeNodeConnections(new Set([id]));
  }, [setNodes, removeNodeConnections]);

  const handleCanvasNodesDelete = useCallback((deleted: Node<CustomNodeData>[]) => {
    // React Flow only knows about visible edges. Remove hidden incident edges too.
    removeNodeConnections(new Set(deleted.map(({ id }) => id)));
  }, [removeNodeConnections]);

  // Bind node callbacks to node data
  const injectCallbacks = useCallback(
    (nodesList: Node<CustomNodeData>[]): Node<CustomNodeData>[] => {
      return nodesList.map((n) => ({
        ...n,
        data: {
          ...n.data,
          onLabelChange: handleLabelChange,
          onColorChange: handleColorChange,
          onDeleteNode: handleDeleteNode,
        },
      }));
    },
    [handleLabelChange, handleColorChange, handleDeleteNode]
  );

  useEffect(() => {
    if (!initialData || initialized.current) return;
    initialized.current = true;

    let raw: string | null = null;
    try {
      raw = localStorage.getItem(MINDMAP_STORAGE_KEY);
    } catch {
      setStorageError("Could not read the saved layout. You can still edit this diagram.");
    }

    const saved = parseMindmapSnapshot(raw);
    if (saved) {
      setNodes(injectCallbacks(saved.nodes));
      setEdges(restoreLegacyRelationshipLabels(saved.edges, initialData.edges));
      return;
    }
    if (raw !== null) setStorageError("The saved layout is invalid. The workspace layout was loaded.");

    const { initialNodes, initialEdges } = buildInitialElements();
    setNodes(injectCallbacks(initialNodes));
    setEdges(initialEdges);
  }, [initialData, buildInitialElements, injectCallbacks, setNodes, setEdges]);

  // Connect edges on canvas
  const onConnect = useCallback(
    (params: Connection) => {
      setEdges((eds) =>
        addEdge(
          {
            ...params,
            type: "smoothstep",
            markerEnd: { type: MarkerType.ArrowClosed },
            style: { stroke: "#60A5FA", strokeWidth: 2 },
          },
          eds
        )
      );
    },
    [setEdges]
  );

  // Add new custom node
  const handleAddNode = () => {
    const idParts = crypto.getRandomValues(new Uint32Array(4));
    const newId = `custom-node-${idParts.join("-")}`;
    const { x, y, zoom } = getViewport();
    const preset = PRESET_COLORS[Math.floor(Math.random() * PRESET_COLORS.length)];
    const newNode: Node<CustomNodeData> = {
      id: newId,
      type: "editableNode",
      position: {
        x: ((viewport.current?.clientWidth ?? 0) / 2 - x) / zoom - 65,
        y: ((viewport.current?.clientHeight ?? 0) / 2 - y) / zoom - 20,
      },
      data: {
        label: "New Node",
        bgColor: preset.bg,
        borderColor: preset.border,
        textColor: preset.text,
        onLabelChange: handleLabelChange,
        onColorChange: handleColorChange,
        onDeleteNode: handleDeleteNode,
      },
    };
    setNodes((nds) => [...nds, newNode]);
    setSelectedNodeId(newId);
    setFilters(EMPTY_GRAPH_FILTERS);
  };

  const handleResetLayout = () => {
    setIsSaved(false);
    try {
      localStorage.removeItem(MINDMAP_STORAGE_KEY);
      setStorageError(null);
    } catch {
      setStorageError("The layout was reset here, but the saved layout could not be removed.");
    }
    const { initialNodes, initialEdges } = buildInitialElements();
    setNodes(injectCallbacks(initialNodes));
    setEdges(initialEdges);
    setSelectedNodeId(null);
    setResetCount((count) => count + 1);
  };

  const handleSaveLayout = () => {
    try {
      localStorage.setItem(MINDMAP_STORAGE_KEY, serializeMindmapSnapshot({ nodes, edges }));
      setStorageError(null);
      setIsSaved(true);
    } catch {
      setIsSaved(false);
      setStorageError("Could not save this layout. Your edits are still available in this tab.");
    }
  };

  const listData = useMemo(() => ({
    nodes: nodes.map(({ id, data }) => ({ id, label: data.label, status: data.status })),
  }), [nodes]);
  const visibleIds = useMemo(() => new Set(filterGraphNodes(listData.nodes, filters).map(({ id }) => id)), [listData, filters]);
  const visibleNodes = useMemo(() => nodes.filter(({ id }) => visibleIds.has(id)), [nodes, visibleIds]);
  const visibleEdges = useMemo(() => edges.filter(({ source, target }) => visibleIds.has(source) && visibleIds.has(target)), [edges, visibleIds]);
  const selectedNode = visibleNodes.find(({ id }) => id === selectedNodeId);

  if (!initialData) return null;

  return (
    <DiagramFrame title="Workspace mindmap">
      {nodes.some(({ id }) => id === "hub-1") && (
        <p className="text-sm text-fg-soft">Starter mindmap for an empty workspace. You can edit and save it here.</p>
      )}
      {storageError && <p role="alert" className="text-sm text-danger">{storageError}</p>}
      {isSaved && <p role="status" className="text-sm text-success">Saved!</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={handleAddNode}><Plus size={14} /> Add Node</Button>
        <Button size="sm" variant="secondary" onClick={handleSaveLayout}><Save size={14} /> Save Layout</Button>
        <Button size="sm" variant="outline" onClick={handleResetLayout}><RotateCcw size={14} /> Reset Layout</Button>
      </div>
      <ul aria-label="Relationship legend" className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-fg-soft">
        <li className="flex items-center gap-2"><span aria-hidden="true" className="w-5 border-t-2 border-blue-400" /> Explicit relationship</li>
        <li className="flex items-center gap-2"><span aria-hidden="true" className="w-5 border-t-2 border-dashed border-slate-400" /> Inferred relationship</li>
      </ul>
      <div className="diagram-layout">
        <div className="min-w-0 space-y-2">
          <GraphViewportControls fitKey={JSON.stringify([filters, resetCount])} selectedId={selectedNode?.id} />
          <div ref={viewport} role="region" aria-label="Mindmap canvas" className="diagram-canvas">
            <ReactFlow
              nodes={visibleNodes}
              edges={visibleEdges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onNodesDelete={handleCanvasNodesDelete}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, node) => setSelectedNodeId(node.id)}
              onPaneClick={() => setSelectedNodeId(null)}
              minZoom={0.05}
              maxZoom={2}
              proOptions={{ hideAttribution: true }}
            >
              <Background gap={24} color={themeMode === "dark" ? "#334155" : "#E2E8F0"} />
              <Controls showFitView={false} />
              <GraphMiniMap
                nodeColor={(node: Node<CustomNodeData>) => node.data.bgColor || "#3B82F6"}
                maskColor={themeMode === "dark" ? "rgba(0, 0, 0, 0.6)" : "rgba(240, 240, 240, 0.6)"}
                pannable
                zoomable
              />
            </ReactFlow>
          </div>
        </div>
        <div className="min-w-0 space-y-3">
          {selectedNode && (
            <section aria-label="Node Properties" className="space-y-3 rounded-lg border border-border bg-surface p-3">
              <div className="flex items-center justify-between border-b border-border pb-2">
                <span className="text-xs font-bold uppercase tracking-wider text-fg-soft flex items-center gap-1.5">
                  <Type size={13} /> Node Properties
                </span>
                <button
                  onClick={() => setSelectedNodeId(null)}
                  className="text-xs text-fg-soft hover:text-fg font-semibold"
                >
                  Close
                </button>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="mindmap-label" className="text-sm font-medium text-fg">Label Text</label>
                <input
                  type="text"
                  id="mindmap-label"
                  value={selectedNode.data.label || ""}
                  onChange={(e) => handleLabelChange(selectedNode.id, e.target.value)}
                  className="w-full text-sm px-2.5 py-1.5 rounded-md border border-border bg-surface-alt text-fg focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>

              <div className="space-y-1.5">
                <p className="text-sm font-medium text-fg flex items-center gap-1">
                  <Palette size={12} /> Color Presets
                </p>
                <div className="grid grid-cols-4 gap-1.5">
                  {PRESET_COLORS.map((preset, idx) => (
                    <button
                      key={idx}
                      onClick={() => handleColorChange(selectedNode.id, preset.bg, preset.border, preset.text)}
                      className="h-6 w-full rounded border transition-transform hover:scale-105 focus:outline-none"
                      style={{ backgroundColor: preset.bg, borderColor: preset.border }}
                      title={preset.name}
                    />
                  ))}
                </div>
              </div>

              {!selectedNode.data.isHub && (
                <div className="pt-2 border-t border-border flex justify-end">
                  <Button
                    size="sm"
                    variant="danger"
                    className="w-full"
                    onClick={() => handleDeleteNode(selectedNode.id)}
                  >
                    Delete Node
                  </Button>
                </div>
              )}
            </section>
          )}
          <GraphProjectList
            data={listData}
            onSelect={setSelectedNodeId}
            selectedId={selectedNode?.id ?? null}
            filters={filters}
            onFiltersChange={setFilters}
          />
        </div>
      </div>
    </DiagramFrame>
  );
}
