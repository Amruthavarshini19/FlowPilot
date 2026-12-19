/**
 * The drag-and-drop canvas (React Flow). Used two ways:
 * - in the workflow editor: move boxes, drag from a box's output dot to another box to connect them,
 *   click + under an output to add a step there, select and press Delete to remove a box or an arrow;
 * - on a run's page, read-only: each box lights up green, red or amber as its step runs.
 *
 * Box positions are saved in the workflow (node.position). Workflows without positions (templates,
 * imports) are laid out automatically, top to bottom.
 */
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  applyNodeChanges,
  getNodesBounds,
  useNodesInitialized,
  useReactFlow,
  useStore,
  type Connection,
  type Edge,
  type Node,
  type NodeChange,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "./canvas.css"; // after React Flow's own styles, so ours win
import { AlertTriangle, Plus } from "lucide-react";
import { NodeIcon } from "@/components/run";
import { handleLabel, handlesFor } from "@/lib/handles";
import type { Definition, FlowEdge, NodeTypeInfo } from "@/lib/api";

export const NODE_W = 240;
const COL = 290;
const ROW = 140;
const HANDLE_ORDER = ["next", "true", "each", "found", "false", "done", "not_found"];

type XY = { x: number; y: number };

/** A tidy top-to-bottom tree from the trigger. Branches spread sideways; shared steps keep their first place. */
export function autoLayout(def: Definition): Record<string, XY> {
  const out: Record<string, XY> = {};
  const byId = new Map(def.nodes.map((n) => [n.id, n]));
  const kids = (id: string) =>
    def.edges
      .filter((e) => e.source === id && byId.has(e.target))
      .sort((a, b) => HANDLE_ORDER.indexOf(a.handle) - HANDLE_ORDER.indexOf(b.handle))
      .map((e) => e.target);
  const owner = new Map<string, string[]>(); // the children each node is responsible for placing
  const seen = new Set<string>();
  const trigger = def.nodes.find((n) => n.type.startsWith("trigger."));
  const claim = (id: string) => {
    seen.add(id);
    const mine = kids(id).filter((k) => !seen.has(k));
    mine.forEach((k) => seen.add(k));
    owner.set(id, mine);
    mine.forEach(claim);
  };
  if (trigger) claim(trigger.id);
  const width = (id: string): number => Math.max(1, (owner.get(id) ?? []).reduce((s, k) => s + width(k), 0));
  const place = (id: string, left: number, depth: number) => {
    const w = width(id);
    out[id] = { x: (left + w / 2) * COL - COL / 2, y: depth * ROW };
    let cursor = left;
    for (const k of owner.get(id) ?? []) {
      place(k, cursor, depth + 1);
      cursor += width(k);
    }
  };
  if (trigger) place(trigger.id, 0, 0);
  const bottom = Math.max(0, ...Object.values(out).map((p) => p.y)) + ROW * 1.5;
  def.nodes.filter((n) => !out[n.id]).forEach((n, i) => (out[n.id] = { x: i * COL, y: bottom }));
  return out;
}

/** Pin every box where it is now, so connecting or deleting doesn't re-run the automatic layout under the user. */
export function freezePositions(def: Definition): Definition {
  if (def.nodes.every((n) => n.position)) return def;
  const at = positionsOf(def);
  return { ...def, nodes: def.nodes.map((n) => ({ ...n, position: n.position ?? at[n.id] })) };
}

export function positionsOf(def: Definition): Record<string, XY> {
  const auto = def.nodes.every((n) => n.position) ? {} : autoLayout(def);
  return Object.fromEntries(def.nodes.map((n) => [n.id, n.position ?? auto[n.id]]));
}

// ---- The box ----------------------------------------------------------------------------

export type StepStatus = "succeeded" | "failed" | "running" | "retrying" | "waiting" | "unknown" | "skipped" | "pending" | string;

type BoxData = {
  name: string;
  typeLabel: string;
  icon: string;
  category: string;
  handles: string[];
  handleNames: Record<string, string>;
  isTrigger: boolean;
  issues: number;
  status?: StepStatus;
  dimmed?: boolean;
  onAdd?: (handle: string) => void;
};

const Box = memo(function Box({ data, selected }: NodeProps<Node<BoxData>>) {
  const many = data.handles.length > 1;
  return (
    <div
      className={`canvasNode cat-${data.category} ${data.handles.length > 3 ? "manyExits" : ""} ${selected ? "selected" : ""} ${data.issues ? "hasIssue" : ""} ${data.status ? `st-${data.status}` : ""} ${data.dimmed ? "dimmed" : ""}`}
      style={{ width: NODE_W }}
    >
      {!data.isTrigger && <Handle type="target" position={Position.Top} className="canvasHandle" />}
      <span className="nodeIcon">
        <NodeIcon icon={data.icon} />
      </span>
      <span className="canvasText">
        <b title={data.name}>{data.name}</b>
        <small>{data.typeLabel}</small>
      </span>
      {data.issues > 0 && <AlertTriangle className="issueIcon" aria-label="Needs settings" />}
      {data.status && <span className={`statusDot ${data.status}`} title={data.status} />}
      {data.handles.map((h, i) => {
        const left = `${((i + 1) / (data.handles.length + 1)) * 100}%`;
        return (
          <div key={h}>
            <Handle id={h} type="source" position={Position.Bottom} className="canvasHandle" style={{ left }} />
            {many && <span className={`handleLabel${data.handles.length > 3 && i % 2 ? " lower" : ""}`} style={{ left }} title={data.handleNames[h] ?? h}>{data.handleNames[h] ?? h}</span>}
            {data.onAdd && (
              <button
                type="button"
                className="nodrag canvasAdd"
                style={{ left }}
                aria-label={`Add a step after “${data.name}”${many ? ` (${data.handleNames[h] ?? h})` : ""}`}
                title="Add a step here"
                onClick={(e) => {
                  e.stopPropagation();
                  data.onAdd!(h);
                }}
              >
                <Plus />
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
});

const nodeTypes = { box: Box };

const READABLE_ZOOM = 0.7;

/** Show the whole flow if it fits at a readable size; otherwise start at the top (the trigger), readable. */
function InitialView({ nodeCount }: { nodeCount: number }) {
  const rf = useReactFlow();
  const ready = useNodesInitialized();
  const width = useStore((s) => s.width);
  const done = useRef(false);
  useEffect(() => {
    if (!ready || !width || done.current || nodeCount === 0) return;
    done.current = true;
    void rf.fitView({ padding: 0.2, maxZoom: 1 }).then(() => {
      if (rf.getZoom() >= READABLE_ZOOM) return;
      const b = getNodesBounds(rf.getNodes());
      void rf.setViewport({ x: width / 2 - (b.x + b.width / 2) * READABLE_ZOOM, y: 28 - b.y * READABLE_ZOOM, zoom: READABLE_ZOOM });
    });
  }, [ready, width, rf, nodeCount]);
  return null;
}

// ---- The canvas ---------------------------------------------------------------------------

type Props = {
  def: Definition;
  types: Record<string, NodeTypeInfo>;
  selected?: string | null;
  onSelect?: (id: string | null) => void;
  issuesFor?: (id: string) => number;
  /** Editing callbacks. Leave out for a read-only canvas. */
  edit?: {
    onChange: (def: Definition) => void;
    onAdd: (source: string, handle: string) => void;
    /** Boxes and arrows removed with the Delete key (arrows attached to removed boxes are not listed). */
    onDelete: (nodeIds: string[], edgeIds: string[]) => void;
  };
  status?: Record<string, StepStatus>;
  className?: string;
};

export const edgeId = (e: FlowEdge) => `${e.source}:${e.handle}->${e.target}`;

export function FlowCanvas({ def, types, selected, onSelect, issuesFor, edit, status, className }: Props) {
  const positions = useMemo(() => positionsOf(def), [def]);
  // Callbacks change identity on every parent render; read them through refs so boxes aren't rebuilt mid-drag.
  const editRef = useRef(edit);
  editRef.current = edit;
  const canEdit = !!edit;
  const issueCounts = JSON.stringify(def.nodes.map((n) => issuesFor?.(n.id) ?? 0));
  const statusKey = JSON.stringify(status ?? null);

  const build = useCallback(
    (): Node<BoxData>[] =>
      def.nodes.map((n) => {
        const t = types[n.type];
        return {
          id: n.id,
          type: "box",
          position: positions[n.id],
          selected: selected === n.id,
          deletable: canEdit && !n.type.startsWith("trigger."),
          data: {
            name: n.name || t?.label || n.type,
            typeLabel: t?.label ?? n.type,
            icon: t?.icon ?? "",
            category: t?.category ?? "action",
            handles: handlesFor(t, n.config),
            handleNames: Object.fromEntries(handlesFor(t, n.config).map((h) => [h, handleLabel(h, t, n.config)])),
            isTrigger: n.type.startsWith("trigger."),
            issues: (JSON.parse(issueCounts) as number[])[def.nodes.indexOf(n)] ?? 0,
            status: status?.[n.id],
            dimmed: !!status && !status[n.id],
            onAdd: canEdit ? (h: string) => editRef.current?.onAdd(n.id, h) : undefined,
          },
        };
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- status/issues are compared by value
    [def, types, positions, selected, canEdit, issueCounts, statusKey],
  );
  // React Flow needs to own positions while a box is being dragged; everything else comes from the definition.
  const [nodes, setNodes] = useState<Node<BoxData>[]>(build);
  useEffect(() => setNodes(build()), [build]);

  const edges: Edge[] = useMemo(
    () =>
      def.edges.map((e) => {
        const ran = status && status[e.source] && status[e.target];
        return {
          id: edgeId(e),
          source: e.source,
          target: e.target,
          sourceHandle: e.handle,
          type: "smoothstep",
          className: ran ? "ran" : undefined,
          deletable: canEdit,
          markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
        };
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [def.edges, statusKey, canEdit],
  );

  const onNodesChange = (changes: NodeChange<Node<BoxData>>[]) => {
    setNodes((ns) => applyNodeChanges(changes, ns));
    const edit = editRef.current;
    if (!edit) return;
    // Save where a box was dropped (positions don't count as unpublished changes).
    const moved = new Map<string, XY>();
    for (const c of changes) if (c.type === "position" && c.dragging === false && c.position) moved.set(c.id, c.position);
    if (moved.size) {
      edit.onChange({
        ...def,
        nodes: def.nodes.map((n) => {
          const p = moved.get(n.id) ?? n.position ?? positions[n.id];
          return { ...n, position: { x: Math.round(p.x), y: Math.round(p.y) } };
        }),
      });
    }
  };

  const onConnect = (c: Connection) => {
    const edit = editRef.current;
    if (!edit || !c.source || !c.target || c.source === c.target) return;
    const target = def.nodes.find((n) => n.id === c.target);
    if (!target || target.type.startsWith("trigger.")) return;
    const handle = c.sourceHandle ?? "next";
    if (def.edges.some((e) => e.source === c.source && e.target === c.target && e.handle === handle)) return;
    const pinned = freezePositions(def);
    edit.onChange({ ...pinned, edges: [...pinned.edges, { source: c.source, target: c.target, handle }] });
  };

  return (
    <div className={`canvasWrap ${className ?? ""}`}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onConnect={onConnect}
        onNodeClick={(_, n) => onSelect?.(n.id)}
        onPaneClick={() => onSelect?.(null)}
        onDelete={({ nodes: goneNodes, edges: goneEdges }) => {
          const ids = new Set(goneNodes.map((n) => n.id));
          editRef.current?.onDelete([...ids], goneEdges.filter((e) => !ids.has(e.source) && !ids.has(e.target)).map((e) => e.id));
        }}
        nodesDraggable={canEdit}
        nodesConnectable={canEdit}
        connectionRadius={36}
        deleteKeyCode={canEdit ? ["Delete", "Backspace"] : null}
        // The page scrolls with the mouse wheel; zoom with Ctrl + wheel, pinch, or the +/- buttons.
        zoomOnScroll={false}
        preventScrolling={false}
        minZoom={0.3}
        maxZoom={1.5}
      >
        <InitialView nodeCount={def.nodes.length} />
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
