import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { VARC_DEFAULTS, varcPlan, type VarcOptions } from "@/components/VarcFields";
import { QuestionView } from "@/components/QuestionView";
import { generatorText } from "@/lib/utils";
import type { Question } from "@/lib/types";

const six = { easy: 6, medium: 6, hard: 6 };
const O: VarcOptions = {
  verbal: ["PARAJUMBLE", "SUMMARY", "ODDOUT", "PLACEMENT", "COMPLETION"].map((c) => ({ code: `VARC.VA.${c}`, name: c, counts: six, total: 18 })),
  areas: [{ code: "philosophy", name: "Philosophy", counts: { easy: 1, medium: 1, hard: 1 }, total: 3 }],
  passages: { easy: 9, medium: 9, hard: 9 }, max_per_passage: 5, ai: false,
};
const plan = (section: string, topics: string[], level: string, s = {}, o = O) => varcPlan(o, section, topics, level, { ...VARC_DEFAULTS, ...s });

describe("VARC settings", () => {
  it("adds up passages and verbal questions", () => {
    expect(plan("VARC.RC", [], "mixed", { passages: 3, perPassage: 4 })).toMatchObject({ total: 12, verbal: 0 });
    expect(plan("", [], "mixed", { passages: 2, perPassage: 4, verbal: 6 })).toMatchObject({ total: 14, passages: 2, verbal: 6 });
    expect(plan("VARC.VA", [], "mixed", { verbal: 10 })).toMatchObject({ total: 10, passages: 0 });
  });
  it("never asks for more than exists or than 30 questions", () => {
    expect(plan("VARC.VA", ["VARC.VA.SUMMARY"], "hard", { verbal: 20 }).total).toBe(6);
    expect(plan("VARC.VA", ["VARC.VA.SUMMARY"], "mixed", { verbal: 20 }).total).toBe(18);
    expect(plan("VARC.RC", [], "hard", { passages: 10, perPassage: 3 }).passages).toBe(9);
    expect(plan("VARC.RC", [], "easy", { area: "philosophy", passages: 4 }).passages).toBe(1);
    for (let perPassage = 1; perPassage <= 5; perPassage++) for (const verbal of [1, 15, 30]) {
      const p = plan("", [], "mixed", { passages: 10, perPassage, verbal });
      expect(p.total).toBeLessThanOrEqual(30);
      expect(p.verbal).toBeGreaterThan(0);
    }
  });
  it("lifts the library's limits only when an AI model may write", () => {
    const ai = { ...O, ai: true };
    expect(plan("VARC.VA", ["VARC.VA.SUMMARY"], "hard", { verbal: 20 }, ai).total).toBe(20);
    expect(plan("VARC.VA", ["VARC.VA.SUMMARY"], "hard", { verbal: 20, source: "library" }, ai).total).toBe(6);
  });
  it("names where questions come from", () => {
    expect(["library:varc-v1", "template:qa-v1", "llm:x"].map(generatorText)).toEqual(["Zenith's library", "validated templates", "written by AI, checked"]);
  });
});

describe("answers made of sentence numbers", () => {
  const q = (type: string) => ({ id: "q", qtype: "tita", stem: "s", options: [], difficulty: "easy", topic: "t", bookmarked: false, answer_format: { type, hint: "Type the four sentence numbers in order, without spaces." } }) as unknown as Question;
  it("accepts an order however it is typed, without a sign button", () => {
    const onAnswer = vi.fn();
    render(<QuestionView q={q("sequence")} number={1} total={1} answer={null} onAnswer={onAnswer} />);
    fireEvent.change(screen.getByLabelText("Order of the sentences"), { target: { value: "3-1-4-2" } });
    expect(onAnswer).toHaveBeenLastCalledWith("3142");
    expect(screen.queryByLabelText("Change sign")).toBeNull();
  });
  it("takes one digit for the odd sentence", () => {
    const onAnswer = vi.fn();
    render(<QuestionView q={q("sentence")} number={1} total={1} answer={null} onAnswer={onAnswer} />);
    fireEvent.change(screen.getByLabelText("Sentence that does not belong"), { target: { value: "42" } });
    expect(onAnswer).toHaveBeenLastCalledWith("4");
  });
});
