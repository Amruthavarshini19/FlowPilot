import { describe, expect, it } from "vitest";
import { formatDate, formatDateTime, formatINRFromPaise, formatNumber, greeting, initials } from "./format";

describe("India formatting", () => {
  it("groups numbers in lakhs", () => {
    expect(formatNumber(125000)).toBe("1,25,000");
    expect(formatINRFromPaise(12_500_000)).toBe("₹1,25,000");
    expect(formatINRFromPaise(845_050)).toBe("₹8,450.50");
  });

  it("shows dates as DD MMM YYYY in IST", () => {
    // 20:00 UTC on 17 Dec is already 18 Dec in India.
    expect(formatDate("2026-12-17T20:00:00Z")).toBe("18 Dec 2026");
    expect(formatDateTime("2026-12-18T10:35:00Z")).toBe("18 Dec 2026, 4:05 PM IST");
  });

  it("greets by Indian time of day", () => {
    expect(greeting(new Date("2026-12-18T03:00:00Z"))).toBe("Good morning"); // 8:30 AM IST
    expect(greeting(new Date("2026-12-18T10:35:00Z"))).toBe("Good afternoon"); // 4:05 PM IST
  });

  it("makes initials", () => {
    expect(initials("Priya Raman")).toBe("PR");
    expect(initials("madras threads pvt ltd")).toBe("MT");
  });
});
