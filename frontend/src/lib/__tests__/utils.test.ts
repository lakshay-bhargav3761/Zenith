import { describe, expect, it } from "vitest";
import { addDays, clock, duration, formatBytes, pct, safeNext } from "@/lib/utils";

describe("safeNext", () => {
  it("accepts in-app paths", () => {
    expect(safeNext("/revision")).toBe("/revision");
    expect(safeNext("/practice-generator/session/abc?x=1")).toBe("/practice-generator/session/abc?x=1");
  });
  it("rejects anything that could leave the app", () => {
    for (const bad of [null, "", "https://evil.example", "//evil.example", "/\\evil.example", "revision"]) {
      expect(safeNext(bad)).toBeNull();
    }
  });
});

describe("formatting", () => {
  it("formats durations", () => {
    expect(duration(0)).toBe("0m");
    expect(duration(16)).toBe("16s");
    expect(duration(600)).toBe("10m");
    expect(duration(3900)).toBe("1h 5m");
  });
  it("formats the session clock", () => {
    expect(clock(59)).toBe("0:59");
    expect(clock(1199)).toBe("19:59");
    expect(clock(3661)).toBe("1:01:01");
    expect(clock(-5)).toBe("0:00");
  });
  it("formats percentages and sizes", () => {
    expect(pct(0.5)).toBe("50%");
    expect(pct(null)).toBe("—");
    expect(formatBytes(770)).toBe("770 B");
  });
  it("adds calendar days across month and year ends", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2027-03-01", -1)).toBe("2027-02-28");
  });
});
