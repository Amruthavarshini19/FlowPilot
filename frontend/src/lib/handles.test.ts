import { describe, expect, it } from "vitest";
import type { NodeTypeInfo } from "@/lib/api";
import { handleKey, handleLabel, handlesFor } from "@/lib/handles";

const classify: NodeTypeInfo = {
  type: "ai.classify", label: "AI: Classify", category: "ai", description: "", icon: "tags", handles: ["needs_review"],
  dynamic_handles: { from: "labels", extra: ["needs_review"] }, fields: [],
  defaults: { labels: [{ key: "Sales", value: "" }, { key: "Spam", value: "" }] },
}; // prettier-ignore

describe("exits that follow the settings", () => {
  it("gives AI classify one exit per label plus Needs review", () => {
    expect(handlesFor(classify, { labels: [{ key: "Sales lead", value: "" }, { key: "Support", value: "" }, { key: " ", value: "" }] }))
      .toEqual(["sales_lead", "support", "needs_review"]); // prettier-ignore
    expect(handlesFor(classify)).toEqual(["sales", "spam", "needs_review"]); // defaults before settings exist
  });
  it("names exits with the label as typed", () => {
    const cfg = { labels: [{ key: "Sales lead", value: "" }] };
    expect(handleLabel("sales_lead", classify, cfg)).toBe("Sales lead");
    expect(handleLabel("needs_review", classify, cfg)).toBe("Needs review");
    expect(handleLabel("true")).toBe("Yes");
    expect(handleLabel("partnership")).toBe("Partnership");
  });
  it("matches the backend's key rule", () => {
    expect(handleKey("  Billing / Refunds ")).toBe("billing_refunds");
    expect(handleKey("!!!")).toBe("other");
  });
});
