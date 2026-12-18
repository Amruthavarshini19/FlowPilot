import { describe, expect, it } from "vitest";
import type { Definition, NodeTypeInfo } from "@/lib/api";
import { autoLayout, freezePositions, positionsOf } from "@/components/canvas";
import { insertAfter, placeNewStep, removeNode } from "./WorkflowEditor";

const type = (t: string, handles = ["next"]): NodeTypeInfo => ({
  type: t, label: t === "action.email" ? "Send email" : "If / else", category: "action", description: "", icon: "", handles, fields: [], defaults: { to: "" },
}); // prettier-ignore

const base: Definition = {
  nodes: [
    { id: "start", type: "trigger.webhook", name: "Hook", config: {} },
    { id: "save", type: "data.set", name: "Save", config: {} },
  ],
  edges: [{ source: "start", target: "save", handle: "next" }],
};

describe("workflow graph editing", () => {
  it("inserts a step between two steps", () => {
    const { def, id } = insertAfter(base, "start", "next", type("action.email"));
    expect(id).toBe("send_email");
    expect(def.edges).toEqual([
      { source: "start", target: "send_email", handle: "next" },
      { source: "send_email", target: "save", handle: "next" },
    ]);
    expect(def.nodes.find((n) => n.id === id)?.config).toEqual({ to: "" });
  });

  it("gives every new step a unique id", () => {
    const one = insertAfter(base, "save", "next", type("action.email"));
    const two = insertAfter(one.def, one.id, "next", type("action.email"));
    expect(two.id).toBe("send_email_2");
  });

  it("removing a simple step joins its neighbours", () => {
    const { def, id } = insertAfter(base, "start", "next", type("action.email"));
    expect(removeNode(def, id, type("action.email")).edges).toEqual([{ source: "start", target: "save", handle: "next" }]);
  });

  it("lays out the flow top to bottom, with branches side by side", () => {
    let { def } = insertAfter(base, "save", "next", type("logic.condition", ["true", "false"]));
    def = insertAfter(def, "if_else", "true", type("action.email")).def;
    def = insertAfter(def, "if_else", "false", type("action.email")).def;
    const p = autoLayout(def);
    expect(p.start.y).toBeLessThan(p.save.y);
    expect(p.save.y).toBeLessThan(p.if_else.y);
    expect(p.send_email.y).toBe(p.send_email_2.y);
    expect(p.send_email.x).toBeLessThan(p.send_email_2.x); // "Yes" on the left, "No" on the right
    expect(p.if_else.x).toBe((p.send_email.x + p.send_email_2.x) / 2);
  });

  it("keeps saved positions and places unconnected steps below the flow", () => {
    const def = { ...base, nodes: [...base.nodes, { id: "loose", type: "data.set", name: "Loose", config: {} }] };
    const p = autoLayout(def);
    expect(p.loose.y).toBeGreaterThan(p.save.y);
    const placed = { ...def, nodes: def.nodes.map((n, i) => ({ ...n, position: { x: i * 10, y: 5 } })) };
    expect(positionsOf(placed).loose).toEqual({ x: 20, y: 5 });
  });

  it("places a new step under the one it follows on an arranged canvas", () => {
    const arranged = { ...base, nodes: base.nodes.map((n, i) => ({ ...n, position: { x: 50, y: i * 140 } })) };
    const { def, id } = insertAfter(arranged, "start", "next", type("action.email"));
    const placed = placeNewStep(def, "start", id);
    const pos = Object.fromEntries(placed.nodes.map((n) => [n.id, n.position]));
    expect(pos[id]).toEqual({ x: 50, y: 140 });
    expect(pos.save).toEqual({ x: 50, y: 280 }); // pushed down to make room
    expect(placeNewStep(insertAfter(base, "start", "next", type("action.email")).def, "start", "send_email")).toEqual(
      insertAfter(base, "start", "next", type("action.email")).def,
    ); // never-arranged canvases keep using the automatic layout
  });

  it("pins boxes where they are before a structural edit", () => {
    const pinned = freezePositions(base);
    expect(pinned.nodes.every((n) => n.position)).toBe(true);
    expect(Object.fromEntries(pinned.nodes.map((n) => [n.id, n.position]))).toEqual(autoLayout(base));
    expect(freezePositions(pinned)).toBe(pinned);
  });
});
