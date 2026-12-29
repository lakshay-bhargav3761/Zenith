import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { post } from "@/lib/api";
import { syncStudy } from "@/lib/sync";
import type { Revision as Rev } from "@/lib/types";
import { cn, fmtDate } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/form";
import { Dialog } from "@/components/ui/misc";

export const RATINGS = [
  { v: 1, label: "Forgot", hint: "Back to a 1-day gap" },
  { v: 2, label: "Hard", hint: "Shorter next gap" },
  { v: 3, label: "Good", hint: "Normal next step" },
  { v: 4, label: "Easy", hint: "Longer next gap" },
];

export function CompleteDialog({ r, onClose }: { r: Pick<Rev, "id" | "subtopic">; onClose: () => void }) {
  const qc = useQueryClient();
  const [rating, setRating] = useState(3);
  const [notes, setNotes] = useState("");
  const m = useMutation({
    mutationFn: () => post<{ next: Rev | null }>(`/revisions/${r.id}/complete`, { rating, notes: notes || null }),
    onSuccess: (res) => {
      toast.success(res.next ? `Next revision on ${fmtDate(res.next.due_date)}` : "Topic retired from revision: you have it well in hand");
      void qc.invalidateQueries({ queryKey: ["practice-session"] }); // the revision's own practice set shows it as completed
      void syncStudy(qc);
      onClose();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Complete revision: ${r.subtopic}`} description="For a revision you did without its practice set. Your rating sets the next gap only; mastery and accuracy come from answered questions. Finishing the practice set completes a revision by itself."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={m.isPending} onClick={() => m.mutate()}><CheckCircle2 /> Mark complete</Button></>}>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Recall rating">
        {RATINGS.map((x) => (
          <button key={x.v} role="radio" aria-checked={rating === x.v} onClick={() => setRating(x.v)}
            className={cn("rounded-xl border p-3 text-left transition-colors", rating === x.v ? "border-gold bg-surface-2" : "border-line hover:border-line-strong")}>
            <p className="text-sm font-semibold text-fg">{x.label}</p><p className="mt-0.5 text-[11px] text-fg-3">{x.hint}</p>
          </button>
        ))}
      </div>
      <Field label="Notes (optional)" className="mt-4">{(p) => <Textarea {...p} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What to watch for next time" />}</Field>
    </Dialog>
  );
}
