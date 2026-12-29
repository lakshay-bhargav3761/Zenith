import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { PaperArchive, type Archive, type PaperDoc } from "@/components/pyq/PaperArchive";

const doc = (over: Partial<PaperDoc>): PaperDoc => ({
  id: "d1", title: "CAT 2026 Slot 1 question paper (IIM layout)", file_name: "CAT_2026_SLOT_1.pdf", subject: null, doc_type: "full_paper",
  publisher: "Collegedunia", verification: "third_party_copy", verification_note: "Checked: 68 of 68 questions.", permission: "permission_pending",
  license_note: "Link only.", page_count: 46, question_count: 68, expected_questions: 68, section_counts: { VARC: 24, DILR: 22, QA: 22 },
  completeness: "complete", completeness_checked: true, has_answer_key: false, answer_key_kind: "none", has_solutions: false,
  checked_at: "2026-12-18T00:00:00", source_page_url: "https://collegedunia.com/exams/cat/question-paper-2026", stored: false, practice_questions: 0,
  actions: { open: "https://image-static.collegedunia.com/x.pdf", open_external: true, download: null, solutions: null, practice: false },
  ...over,
});

const data: Archive = {
  practice_available: false,
  years: [
    { year: 2026, status: "available", slots: [{
      slot_number: 1, exam_date: "2026-11-29", time_window: "8:30 AM - 10:30 AM", date_source: "", status: "link_only",
      subjects: { VARC: "complete", DILR: "complete", QA: "complete" }, practice_slot_id: null, practice_questions: 0, progress: { status: "not_attempted", tracked: false, attempted: 0 }, documents: [doc({})],
    }] },
    { year: 2016, status: "partial", slots: [{
      slot_number: 2, exam_date: "2016-12-04", time_window: null, date_source: "", status: "partial",
      subjects: { VARC: "partial", DILR: "partial", QA: "partial" }, practice_slot_id: null, practice_questions: 0, progress: { status: "not_attempted", tracked: false, attempted: 0 },
      documents: [doc({ id: "d2", title: "CAT 2016 Slot 2 VARC (reconstructed)", subject: "VARC", doc_type: "section_paper", verification: "partial",
        question_count: 12, expected_questions: 34, completeness: "partial", section_counts: {} })],
    }] },
  ],
};

describe("paper archive", () => {
  it("offers no verification or section filters to students", () => {
    render(<PaperArchive data={data} onPractice={vi.fn()} onStatus={vi.fn()} />);
    expect(screen.queryByRole("combobox", { name: "Verification status" })).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Section" })).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Slot 1.*Not Attempted/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("shows a link-only paper with its real counts and no download or practice actions", () => {
    render(<PaperArchive data={data} onPractice={vi.fn()} onStatus={vi.fn()} />);
    const slot = screen.getByRole("region", { name: "CAT 2026 · Slot 1" });
    expect(within(slot).getByText("Full paper · external link")).toBeInTheDocument();
    expect(within(slot).getByText("68 of 68 questions")).toBeInTheDocument();
    expect(within(slot).getByText("No answer key")).toBeInTheDocument();
    const open = within(slot).getByRole("link", { name: /Open CAT 2026 Slot 1 .* at Collegedunia/ });
    expect(open).toHaveAttribute("href", "https://image-static.collegedunia.com/x.pdf");
    expect(open).toHaveAttribute("target", "_blank");
    expect(within(slot).queryByText(/Download PDF/)).toBeNull();
    expect(within(slot).queryByText(/Start practice/)).toBeNull();
  });

  it("marks incomplete years and keeps partial documents labelled as partial", () => {
    render(<PaperArchive data={data} onPractice={vi.fn()} onStatus={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /CAT 2016/ }));
    const slot = screen.getByRole("region", { name: "CAT 2016 · Slot 2" });
    expect(within(slot).getByText("Partial only")).toBeInTheDocument();
    expect(within(slot).getByText("12 of 34 questions")).toBeInTheDocument();
    expect(within(slot).getAllByText("Partial")).toHaveLength(1);
  });

  it("offers practice only when a slot has imported questions", () => {
    const onPractice = vi.fn();
    const withPractice: Archive = { ...data, years: [{ ...data.years[0], slots: [{ ...data.years[0].slots[0], practice_slot_id: "s1", practice_questions: 5, progress: { status: "in_progress", tracked: true, attempted: 2 } }] }] };
    render(<PaperArchive data={withPractice} onPractice={onPractice} onStatus={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Continue paper/ }));
    expect(onPractice).toHaveBeenCalledWith("s1");
    expect(screen.getByText(/2 of 5 questions answered/)).toBeInTheDocument();
    expect(screen.queryByRole("radio")).toBeNull(); // progress comes from the answers, so there is nothing to set by hand
  });

  it("goes from year to slot to that slot's paper, and lets the student record an external paper", () => {
    const onStatus = vi.fn();
    const s1 = data.years[0].slots[0];
    const two: Archive = { ...data, years: [{ ...data.years[0], slots: [s1, { ...s1, slot_number: 2 }] }, data.years[1]] };
    render(<PaperArchive data={two} onPractice={vi.fn()} onStatus={onStatus} />);
    fireEvent.click(screen.getByRole("button", { name: /^Slot 2/ }));
    expect(screen.getAllByRole("region")).toHaveLength(1);
    expect(screen.getByRole("region", { name: "CAT 2026 · Slot 2" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Completed" }));
    expect(onStatus).toHaveBeenCalledWith(2026, 2, "completed");
  });
});
