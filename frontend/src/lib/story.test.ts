import { describe, expect, it } from "vitest";
import type { RunDetail, StepRecord } from "@/lib/api";
import { runStory } from "@/lib/story";

const step = (p: Partial<StepRecord>): StepRecord => ({
  id: p.node_id ?? "x", node_id: "x", node_type: "data.set", name: "Step", item_index: null, status: "succeeded", handle: "next",
  input: {}, output: {}, error: null, attempts: [], next_attempt_at: null, started_at: null, finished_at: null, duration_ms: 1, ...p,
}); // prettier-ignore

describe("plain-English run story", () => {
  it("tells what happened, skipping data steps", () => {
    const r = {
      status: "succeeded", trigger_type: "webhook", is_test: false, input: { body: { name: "Kavya Nair", order: "ORD-7" } },
      steps: [
        step({ node_id: "start", node_type: "trigger.webhook" }),
        step({ node_id: "tidy", node_type: "data.set" }),
        step({ node_id: "sort", node_type: "ai.classify", output: { label: "Sales", confidence: 95, needs_review: false, urgency: "high" } }),
        step({ node_id: "mail", node_type: "action.email", output: { to: ["owner@example.com"], test_redirected: null } }),
      ],
    } as unknown as RunDetail; // prettier-ignore
    expect(runStory(r).map((l) => l.text)).toEqual([
      "A request arrived from Kavya Nair (ORD-7)",
      "FlowPilot AI sorted it as Sales (95% sure), urgent",
      "Emailed owner@example.com",
      "Finished",
    ]);
  });
  it("says plainly what failed", () => {
    const r = { status: "failed", trigger_type: "schedule", is_test: true, input: {},
      steps: [step({ name: "Check stock", node_type: "action.http", status: "failed", error: { code: "HTTP_503", kind: "retryable", message: "The server answered 503.", details: {} } })],
    } as unknown as RunDetail; // prettier-ignore
    const lines = runStory(r);
    expect(lines[0].text).toBe("Test run. Started on schedule");
    expect(lines[1]).toEqual({ text: "Check stock failed: The server answered 503.", tone: "bad" });
  });
});
