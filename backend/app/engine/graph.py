"""The shape of a workflow (boxes and arrows) and the checks it must pass before it can be published."""

import re
from collections import defaultdict, deque
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.engine.nodes import NODE_TYPES, config_errors

MAX_NODES = 100
NODE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


class Position(BaseModel):
    x: float = 0
    y: float = 0


class Node(BaseModel):
    id: str
    type: str
    name: str = Field(default="", max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)
    position: Position | None = None  # used by the canvas editor (Phase 3)

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not NODE_ID_RE.match(v):
            raise ValueError("Step ids use lowercase letters, numbers and _ (e.g. send_email)")
        return v


class Edge(BaseModel):
    source: str
    target: str
    handle: str = "next"


class Definition(BaseModel):
    nodes: list[Node] = Field(default_factory=list, max_length=MAX_NODES)
    edges: list[Edge] = Field(default_factory=list, max_length=MAX_NODES * 3)


class Issue(BaseModel):
    message: str
    node_id: str | None = None
    kind: str = "structure"  # "settings": a step's own settings; "structure": the shape of the workflow


class Graph:
    """Read-only helpers over a validated definition."""

    def __init__(self, definition: Definition):
        self.definition = definition
        self.nodes = {n.id: n for n in definition.nodes}
        self.out: dict[str, list[Edge]] = defaultdict(list)
        self.incoming: dict[str, list[Edge]] = defaultdict(list)
        for e in definition.edges:
            self.out[e.source].append(e)
            self.incoming[e.target].append(e)

    @classmethod
    def load(cls, raw: dict) -> "Graph":
        return cls(Definition.model_validate(raw))

    @property
    def trigger(self) -> Node | None:
        triggers = [n for n in self.definition.nodes if n.type.startswith("trigger.")]
        return triggers[0] if len(triggers) == 1 else None

    def next_nodes(self, node_id: str, handle: str | None) -> list[str]:
        if handle is None:
            return []
        return [e.target for e in self.out[node_id] if e.handle == handle]

    def reachable(self, start: list[str]) -> set[str]:
        seen: set[str] = set()
        queue = deque(start)
        while queue:
            nid = queue.popleft()
            if nid in seen:
                continue
            seen.add(nid)
            queue.extend(e.target for e in self.out[nid])
        return seen

    def loop_body(self, loop_id: str) -> list[str]:
        """Steps on a loop's “each” path, in run order."""
        order: list[str] = []
        queue = deque(self.next_nodes(loop_id, "each"))
        while queue:
            nid = queue.popleft()
            if nid in order:
                continue
            order.append(nid)
            queue.extend(e.target for e in self.out[nid])
        return order


def validate(raw: dict) -> tuple[Definition | None, list[Issue]]:
    """Every problem that would stop a workflow from running, in plain words."""
    try:
        definition = Definition.model_validate(raw)
    except ValidationError as exc:
        return None, [Issue(message=f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}") for e in exc.errors()]

    issues: list[Issue] = []
    structural: list[Issue] = []  # problems that make the graph checks below meaningless
    g = Graph(definition)
    ids = [n.id for n in definition.nodes]
    for dup in {i for i in ids if ids.count(i) > 1}:
        structural.append(Issue(message=f"Two steps share the id “{dup}”.", node_id=dup))

    triggers = [n for n in definition.nodes if n.type.startswith("trigger.")]
    if not triggers:
        issues.append(Issue(message="Add a trigger: the event that starts the workflow."))
    elif len(triggers) > 1:
        issues.append(Issue(message="A workflow can have only one trigger.", node_id=triggers[1].id))

    for n in definition.nodes:
        if n.type not in NODE_TYPES:
            structural.append(Issue(message=f"“{n.type}” is not a block FlowPilot knows.", node_id=n.id))
            continue
        for err in config_errors(n.type, n.config):
            issues.append(Issue(message=f"{n.name or n.id}: {err}", node_id=n.id, kind="settings"))
        for f in NODE_TYPES[n.type].fields:
            if f.get("required") and not str(n.config.get(f["key"], "") or "").strip():
                issues.append(Issue(message=f"{n.name or n.id}: fill in “{f['label']}”.", node_id=n.id,
                                    kind="missing"))  # fmt: skip

    for e in definition.edges:
        if e.source not in g.nodes or e.target not in g.nodes:
            structural.append(Issue(message=f"An arrow points to a step that doesn't exist ({e.source} → {e.target})."))
            continue
        src_type = NODE_TYPES.get(g.nodes[e.source].type)
        if src_type and e.handle not in src_type.handles_for(g.nodes[e.source].config):
            issues.append(Issue(message=f"“{g.nodes[e.source].name or e.source}” has no “{e.handle}” exit.",
                                node_id=e.source))  # fmt: skip
        if g.nodes[e.target].type.startswith("trigger."):
            issues.append(Issue(message="Nothing can point back to the trigger.", node_id=e.target))

    if structural:
        return definition, structural + issues

    # No cycles: a run must always end.
    indeg = {nid: len(g.incoming[nid]) for nid in g.nodes}
    queue = deque(nid for nid, d in indeg.items() if d == 0)
    visited = 0
    while queue:
        nid = queue.popleft()
        visited += 1
        for e in g.out[nid]:
            indeg[e.target] -= 1
            if indeg[e.target] == 0:
                queue.append(e.target)
    if visited != len(g.nodes):
        issues.append(Issue(message="The arrows form a circle. Use a Loop step to repeat things."))

    if triggers:
        reachable = g.reachable([triggers[0].id])
        for n in definition.nodes:
            if n.id not in reachable:
                issues.append(Issue(message=f"“{n.name or n.id}” isn't connected to the trigger.", node_id=n.id))

    for n in definition.nodes:
        if n.type != "logic.loop":
            continue
        body = g.loop_body(n.id)
        if not body:
            issues.append(Issue(message=f"“{n.name}” has nothing on its “Each item” path.", node_id=n.id))
        for bid in body:
            node = g.nodes[bid]
            if node.type in ("logic.delay", "logic.loop", "logic.approval"):
                issues.append(Issue(message=f"“{node.name}” can't be inside a loop (no delays, approvals or loops "
                                            "in loops).",
                                    node_id=bid))  # fmt: skip
            outside = [e for e in g.incoming[bid] if e.source != n.id and e.source not in body]
            if outside:
                issues.append(Issue(message=f"“{node.name}” is inside a loop but also reached from outside it.",
                                    node_id=bid))  # fmt: skip
    return definition, issues
