import { describe, expect, it } from "vitest";
import type { Definition, NodeTypeInfo } from "@/lib/api";
import { insertAfter, layout, removeNode } from "./WorkflowEditor";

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

  it("lays out branches with their labels", () => {
    let { def } = insertAfter(base, "save", "next", type("logic.condition", ["true", "false"]));
    def = insertAfter(def, "if_else", "true", type("action.email")).def;
    const rows = layout(def).rows.map((r) => [r.node.id, r.via ?? "", r.depth]);
    expect(rows).toEqual([
      ["start", "", 0],
      ["save", "", 0],
      ["if_else", "", 0],
      ["send_email", "true", 1],
    ]);
  });
});
