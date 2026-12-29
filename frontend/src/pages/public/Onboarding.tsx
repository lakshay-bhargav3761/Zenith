import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, ArrowRight, Check } from "lucide-react";
import { toast } from "sonner";
import { Logo } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { ApiError, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Me, Subject } from "@/lib/types";
import { cn, SUBJECTS } from "@/lib/utils";

const STEPS = ["Your target", "Your focus", "Your routine"];

export default function Onboarding() {
  const { me, setMe } = useAuth();
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [saving, setSaving] = useState(false);
  const [v, setV] = useState({
    target_exam: "CAT",
    target_year: me?.profile.target_year ?? 2027,
    target_percentile: "" as string,
    preferred_subjects: [] as Subject[],
    daily_study_minutes: 120,
    daily_question_target: 30,
    study_time: "evening",
    experience: "beginner",
    pace: "steady",
  });
  const toggle = (s: Subject) => setV((x) => ({ ...x, preferred_subjects: x.preferred_subjects.includes(s) ? x.preferred_subjects.filter((y) => y !== s) : [...x.preferred_subjects, s] }));
  const pctValid = v.target_percentile === "" || (Number(v.target_percentile) >= 50 && Number(v.target_percentile) <= 100);

  async function finish() {
    setSaving(true);
    try {
      const m = await post<Me>("/onboarding", {
        target_exam: v.target_exam, target_year: v.target_year, target_percentile: v.target_percentile === "" ? null : Number(v.target_percentile),
        preferred_subjects: v.preferred_subjects.length ? v.preferred_subjects : ["QA", "DILR", "VARC"],
        daily_study_minutes: v.daily_study_minutes, daily_question_target: v.daily_question_target,
        study_preferences: { study_time: v.study_time, experience: v.experience, pace: v.pace },
      });
      setMe(m);
      toast.success("Your workspace is ready");
      nav("/dashboard", { replace: true });
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save your preferences");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-bg">
      <header className="mx-auto flex w-full max-w-3xl items-center justify-between px-5 py-5"><Logo /></header>
      <main className="mx-auto w-full max-w-2xl flex-1 px-5 pb-16">
        <p className="eyebrow">Welcome{me ? `, ${me.user.full_name.split(" ")[0]}` : ""}</p>
        <h1 className="mt-2 text-2xl font-semibold text-fg sm:text-3xl">Let's set up your preparation</h1>
        <ol className="mt-6 flex gap-2" aria-label="Onboarding progress">
          {STEPS.map((s, i) => (
            <li key={s} className="flex-1">
              <div className={cn("h-1 rounded-full", i <= step ? "bg-gold" : "bg-surface-2 border border-line")} />
              <p className={cn("mt-2 text-xs", i === step ? "text-fg" : "text-fg-3")} aria-current={i === step ? "step" : undefined}>{s}</p>
            </li>
          ))}
        </ol>
        <div className="card mt-6 p-6 sm:p-8">
          <AnimatePresence mode="wait">
            <motion.div key={step} initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -12 }} transition={{ duration: 0.2 }}>
              {step === 0 && (
                <div className="grid gap-5 sm:grid-cols-2">
                  <Field label="Target examination">
                    {(p) => <Select {...p} value={v.target_exam} onChange={(e) => setV({ ...v, target_exam: e.target.value })}><option value="CAT">CAT (Common Admission Test)</option></Select>}
                  </Field>
                  <Field label="Target year">
                    {(p) => <Select {...p} value={v.target_year} onChange={(e) => setV({ ...v, target_year: Number(e.target.value) })}>
                      {[2026, 2027, 2028].map((y) => <option key={y} value={y}>CAT {y}</option>)}
                    </Select>}
                  </Field>
                  <Field label="Target percentile (optional)" className="sm:col-span-2" error={pctValid ? undefined : "Enter a value between 50 and 100"}
                    hint="Used only to frame your goals. Zenith does not predict percentiles.">
                    {(p) => <Input {...p} inputMode="decimal" placeholder="e.g. 99" value={v.target_percentile} onChange={(e) => setV({ ...v, target_percentile: e.target.value.replace(/[^\d.]/g, "") })} />}
                  </Field>
                </div>
              )}
              {step === 1 && (
                <div>
                  <p className="text-sm font-medium text-fg">Which sections do you want to prioritise?</p>
                  <p className="mt-1 text-sm text-fg-2">Choose any. Your daily plan will balance these first.</p>
                  <div className="mt-5 grid gap-3">
                    {SUBJECTS.map((s) => {
                      const on = v.preferred_subjects.includes(s.code);
                      return (
                        <button key={s.code} type="button" onClick={() => toggle(s.code)} aria-pressed={on}
                          className={cn("flex items-center justify-between rounded-xl border px-4 py-3.5 text-left transition-colors", on ? "border-gold bg-surface-2" : "border-line hover:border-line-strong")}>
                          <span><span className="font-semibold text-fg">{s.code}</span><span className="ml-2 text-sm text-fg-2">{s.name}</span></span>
                          <span className={cn("grid size-5 place-items-center rounded-md border", on ? "border-gold bg-gold text-black" : "border-line-strong")}>{on && <Check className="size-3.5" />}</span>
                        </button>
                      );
                    })}
                  </div>
                  <Field label="Where are you starting from?" className="mt-6">
                    {(p) => <Select {...p} value={v.experience} onChange={(e) => setV({ ...v, experience: e.target.value })}>
                      <option value="beginner">Just starting</option><option value="intermediate">Covered some topics</option><option value="advanced">Revising and refining</option>
                    </Select>}
                  </Field>
                </div>
              )}
              {step === 2 && (
                <div className="grid gap-5 sm:grid-cols-2">
                  <Field label="Daily study target (minutes)">
                    {(p) => <Input {...p} type="number" min={15} max={720} step={15} value={v.daily_study_minutes} onChange={(e) => setV({ ...v, daily_study_minutes: Number(e.target.value) })} />}
                  </Field>
                  <Field label="Daily question target">
                    {(p) => <Input {...p} type="number" min={0} max={500} value={v.daily_question_target} onChange={(e) => setV({ ...v, daily_question_target: Number(e.target.value) })} />}
                  </Field>
                  <Field label="Preferred study time">
                    {(p) => <Select {...p} value={v.study_time} onChange={(e) => setV({ ...v, study_time: e.target.value })}>
                      <option value="morning">Morning</option><option value="afternoon">Afternoon</option><option value="evening">Evening</option><option value="night">Late night</option>
                    </Select>}
                  </Field>
                  <Field label="Preferred pace">
                    {(p) => <Select {...p} value={v.pace} onChange={(e) => setV({ ...v, pace: e.target.value })}>
                      <option value="steady">Steady and consistent</option><option value="intensive">Intensive</option><option value="light">Light, alongside work or college</option>
                    </Select>}
                  </Field>
                </div>
              )}
            </motion.div>
          </AnimatePresence>
          <div className="mt-8 flex items-center justify-between">
            <Button variant="ghost" onClick={() => setStep((s) => s - 1)} disabled={step === 0}><ArrowLeft /> Back</Button>
            {step < STEPS.length - 1 ? (
              <Button onClick={() => setStep((s) => s + 1)} disabled={!pctValid}>Continue <ArrowRight /></Button>
            ) : (
              <Button onClick={finish} loading={saving} disabled={v.daily_study_minutes < 15}>Go to my dashboard <ArrowRight /></Button>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
