import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Camera, Check, Loader2, Pencil, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api, del, patch } from "@/lib/api";
import { syncStudy } from "@/lib/sync";
import { useAuth } from "@/lib/auth";
import type { Me, Subject } from "@/lib/types";
import { cn, fmtDate, SUBJECTS } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Card } from "@/components/ui/misc";

export function Avatar({ me, size = "size-10" }: { me: Me; size?: string }) {
  const initials = me.user.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  return me.user.avatar_url
    ? <img src={me.user.avatar_url} alt="" className={cn(size, "rounded-full border border-line object-cover")} />
    : <span className={cn(size, "grid place-items-center rounded-full border border-line bg-surface-2 text-sm font-semibold text-gold")} aria-hidden>{initials}</span>;
}

export default function Profile() {
  const { me, setMe } = useAuth();
  const qc = useQueryClient();
  const file = useRef<HTMLInputElement>(null);
  const p = me!.profile;
  const [f, setF] = useState({
    full_name: me!.user.full_name, bio: p.bio ?? "", target_year: p.target_year, target_percentile: p.target_percentile?.toString() ?? "",
    preferred_subjects: p.preferred_subjects, daily_study_minutes: p.daily_study_minutes, daily_question_target: p.daily_question_target,
    study_time: p.study_preferences.study_time ?? "evening", pace: p.study_preferences.pace ?? "steady", experience: p.study_preferences.experience ?? "beginner",
  });
  const saved = useRef(JSON.stringify(f));
  const dirty = JSON.stringify(f) !== saved.current;
  const nameRef = useRef<HTMLInputElement>(null);
  const pctNum = f.target_percentile === "" ? null : Number(f.target_percentile);
  const pctOk = pctNum === null || (pctNum >= 50 && pctNum <= 100);

  type Form = typeof f;
  const save = useMutation({
    mutationFn: (f: Form) => patch<Me>("/profile", {
      full_name: f.full_name, bio: f.bio || null, target_year: f.target_year,
      ...(pctNum === null ? { clear_target_percentile: true } : { target_percentile: pctNum }),
      preferred_subjects: f.preferred_subjects, daily_study_minutes: f.daily_study_minutes, daily_question_target: f.daily_question_target,
      study_preferences: { ...p.study_preferences, study_time: f.study_time, pace: f.pace, experience: f.experience },
    }),
    onSuccess: (m, sent) => { setMe(m); saved.current = JSON.stringify(sent); toast.success("Profile saved"); void syncStudy(qc); },
    onError: (e: Error) => toast.error(e.message),
  });
  const upload = useMutation({
    mutationFn: (file: File) => { const fd = new FormData(); fd.append("file", file); return api<Me>("/profile/avatar", { method: "POST", body: fd }); },
    onSuccess: (m) => { setMe(m); toast.success("Photo updated"); },
    onError: (e: Error) => toast.error(e.message),
  });
  const removeAvatar = useMutation({ mutationFn: () => del<Me>("/profile/avatar"), onSuccess: (m) => { setMe(m); toast.success("Photo removed"); }, onError: (e: Error) => toast.error(e.message) });

  return (
    <div>
      <header className="mb-7 flex flex-col items-center text-center">
        <p className="eyebrow mb-4">Account</p>
        <div className="relative">
          <span className="block rounded-full border-2 border-gold p-1"><Avatar me={me!} size="size-28 text-3xl" /></span>
          <button type="button" onClick={() => file.current?.click()} disabled={upload.isPending} aria-label="Change profile photo" className="absolute bottom-1 right-1 grid size-9 place-items-center rounded-full border border-gold bg-surface text-gold hover:bg-surface-2">
            {upload.isPending ? <Loader2 className="size-4 animate-spin" /> : <Camera className="size-4" />}
          </button>
        </div>
        <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" aria-label="Upload profile photo"
          onChange={(e) => { const x = e.target.files?.[0]; if (x) upload.mutate(x); e.target.value = ""; }} />
        <h1 className="mt-4 text-2xl font-semibold text-fg">{me!.user.full_name}</h1>
        <p className="mt-0.5 text-sm text-fg-2">{me!.user.email}</p>
        <p className="mt-1 text-xs text-fg-3">Member since {fmtDate(me!.user.created_at)}</p>
        <div className="mt-3 flex flex-wrap justify-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={() => { nameRef.current?.scrollIntoView({ block: "center" }); nameRef.current?.focus({ preventScroll: true }); }}><Pencil /> Edit Profile</Button>
          {me!.user.avatar_url && <Button type="button" variant="ghost" size="sm" loading={removeAvatar.isPending} onClick={() => removeAvatar.mutate()}><Trash2 /> Remove photo</Button>}
        </div>
      </header>

      <form onSubmit={(e) => { e.preventDefault(); save.mutate(f); }}>
        <div className="grid items-stretch gap-5 md:grid-cols-2 xl:grid-cols-3">
          <Card className="grid content-start gap-4 p-5 sm:p-6">
            <h2 className="text-[15px] font-semibold text-fg">About You</h2>
            <Field label="Full name" error={f.full_name.trim().length < 2 ? "Enter your name" : undefined}>{(x) => <Input {...x} ref={nameRef} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />}</Field>
            <Field label="Short bio (optional)" hint={`${f.bio.length}/600`}>{(x) => <Textarea {...x} rows={5} maxLength={600} value={f.bio} onChange={(e) => setF({ ...f, bio: e.target.value })} />}</Field>
          </Card>
          <Card className="grid content-start gap-4 p-5 sm:p-6">
            <h2 className="text-[15px] font-semibold text-fg">Preparation Goals</h2>
            <div className="grid grid-cols-2 gap-4">
              <Field label="Target exam">{(x) => <Select {...x} disabled value="CAT"><option>CAT</option></Select>}</Field>
              <Field label="Target year">{(x) => <Select {...x} value={f.target_year} onChange={(e) => setF({ ...f, target_year: Number(e.target.value) })}>{[2026, 2027, 2028, 2029].map((y) => <option key={y} value={y}>CAT {y}</option>)}</Select>}</Field>
            </div>
            <Field label="Target percentile (optional)" error={pctOk ? undefined : "Between 50 and 100"} hint="Used for goal framing only; never predicted.">{(x) => <Input {...x} inputMode="decimal" value={f.target_percentile} onChange={(e) => setF({ ...f, target_percentile: e.target.value.replace(/[^\d.]/g, "") })} />}</Field>
            <fieldset><legend className="mb-2 text-[13px] font-medium text-fg-2">Priority Sections</legend>
              <div className="flex flex-wrap gap-2">
                {SUBJECTS.map((s) => {
                  const on = f.preferred_subjects.includes(s.code as Subject);
                  return (
                    <button type="button" key={s.code} aria-pressed={on} onClick={() => setF({ ...f, preferred_subjects: on ? f.preferred_subjects.filter((x) => x !== s.code) : [...f.preferred_subjects, s.code as Subject] })}
                      className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm", on ? "border-gold bg-surface-2 text-gold" : "border-line text-fg-2 hover:text-fg")}>
                      {on && <Check className="size-3.5" />}{s.code}
                    </button>
                  );
                })}
              </div></fieldset>
          </Card>
          <Card className="grid content-start gap-4 p-5 sm:p-6 md:col-span-2 xl:col-span-1">
            <h2 className="text-[15px] font-semibold text-fg">Study Preferences</h2>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Minutes a day">{(x) => <Input {...x} type="number" min={15} max={720} value={f.daily_study_minutes} onChange={(e) => setF({ ...f, daily_study_minutes: Number(e.target.value) })} />}</Field>
              <Field label="Questions a day">{(x) => <Input {...x} type="number" min={0} max={500} value={f.daily_question_target} onChange={(e) => setF({ ...f, daily_question_target: Number(e.target.value) })} />}</Field>
              <Field label="Study time">{(x) => <Select {...x} value={f.study_time} onChange={(e) => setF({ ...f, study_time: e.target.value })}><option value="morning">Morning</option><option value="afternoon">Afternoon</option><option value="evening">Evening</option><option value="night">Late night</option></Select>}</Field>
              <Field label="Pace">{(x) => <Select {...x} value={f.pace} onChange={(e) => setF({ ...f, pace: e.target.value })}><option value="steady">Steady</option><option value="intensive">Intensive</option><option value="light">Light</option></Select>}</Field>
              <Field label="Stage" className="sm:col-span-2">{(x) => <Select {...x} value={f.experience} onChange={(e) => setF({ ...f, experience: e.target.value })}><option value="beginner">Just starting</option><option value="intermediate">Covered some topics</option><option value="advanced">Revising and refining</option></Select>}</Field>
            </div>
          </Card>
        </div>
        <div className="sticky bottom-0 z-10 -mx-4 mt-6 flex items-center justify-end gap-3 border-t border-line bg-bg px-4 py-3 sm:mx-0 sm:px-0">
          {dirty && <p className="mr-auto text-sm text-fg-2">You have unsaved changes.</p>}
          <Button type="submit" size="lg" loading={save.isPending} disabled={!dirty || !pctOk || f.full_name.trim().length < 2 || f.daily_study_minutes < 15}>Save Profile</Button>
        </div>
      </form>
    </div>
  );
}
