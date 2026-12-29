import { useState } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowRight, BarChart3, BookMarked, CalendarClock, FileUp, FolderOpen, LineChart, RotateCcw, Sparkles, Target, Upload, Wand2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { homeFor, useAuth } from "@/lib/auth";
import { PublicPage } from "./PublicLayout";

const FEATURES = [
  { icon: Sparkles, title: "AI-powered practice generation", body: "Generate CAT-style QA questions, DILR sets and VARC passages for the exact chapter and difficulty you choose. Answers are checked automatically before you see a question, and Quant answers are verified with symbolic maths." },
  { icon: FolderOpen, title: "Intelligent resource management", body: "Upload PDFs, scanned pages, notes, DOCX and text files. Zenith extracts the content, maps it to the CAT syllabus and uses it to ground your practice." },
  { icon: BookMarked, title: "Authentic CAT previous-year questions", body: "Work through real past papers organised by year, slot and section, with original order, shared DILR sets and RC passages kept intact." },
  { icon: Target, title: "Personalised weak-area analysis", body: "Topics are flagged only when the evidence supports it: accuracy over enough attempts, solving time, repeated mistakes and recent trends, with a plain explanation." },
  { icon: RotateCcw, title: "Adaptive revision planning", body: "Mistakes become spaced revisions (Day 1, 2, 4, 7, 15). Intervals then adapt to how well you actually perform." },
  { icon: BarChart3, title: "Detailed performance analytics", body: "Accuracy by subject, topic and difficulty, study time, syllabus coverage, revision effectiveness and PYQ results, exportable as PDF or CSV." },
];

const STEPS = [
  { icon: Upload, title: "Upload your study material", body: "Bring the notes and books you already use. Zenith reads them, including scanned pages, and organises them by CAT topic." },
  { icon: Wand2, title: "Generate personalised CAT practice", body: "Pick QA, DILR or VARC, a chapter and a difficulty. Questions draw on your material and your performance history." },
  { icon: LineChart, title: "Analyse your performance", body: "Every answer is saved. See where you lose marks, where you are slow, and which topics are improving." },
  { icon: CalendarClock, title: "Improve through intelligent revision", body: "Weak topics come back on a spaced schedule and into your daily plan until they are mastered." },
];

function Reveal({ children, delay = 0, className }: { children: React.ReactNode; delay?: number; className?: string }) {
  const reduce = useReducedMotion();
  return (
    <motion.div className={className} initial={reduce ? false : { opacity: 0, y: 18 }} whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }} transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1], delay }}>
      {children}
    </motion.div>
  );
}

function HeroVisual() {
  const [failed, setFailed] = useState(false);
  return (
    <div className="relative aspect-[960/760] w-full overflow-hidden rounded-[28px] border border-line-strong bg-surface shadow-[0_40px_120px_-40px_rgba(0,0,0,0.7)]">
      {failed ? (
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_30%_70%,color-mix(in_oklab,var(--gold)_30%,transparent),transparent_60%),linear-gradient(180deg,var(--surface),var(--bg))]" aria-hidden />
      ) : (
        <img src="/hero-study.svg" alt="A focused study desk lit by a warm lamp at dawn, with books, a laptop showing a rising progress chart, handwritten notes, and a distant summit through the window."
          className="absolute inset-0 h-full w-full object-cover" width={960} height={760} {...{ fetchpriority: "high" }} onError={() => setFailed(true)} />
      )}
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/45 via-transparent to-transparent" aria-hidden />
      <div className="glass absolute bottom-4 left-4 right-4 flex items-center gap-3 rounded-2xl border border-line-strong p-3.5 sm:bottom-6 sm:left-6 sm:right-auto sm:max-w-xs">
        <div className="grid size-10 shrink-0 place-items-center rounded-xl border border-line-strong bg-surface-2"><FileUp className="size-4 text-gold" /></div>
        <div className="min-w-0">
          <p className="text-[13px] font-semibold text-fg">Your notes, your practice</p>
          <p className="text-xs text-fg-2">Upload once. Practise on exactly what you study.</p>
        </div>
      </div>
    </div>
  );
}

export default function Landing() {
  const { me } = useAuth();
  const signedIn = !!me;
  return (
    <PublicPage>
      {/* Hero */}
      <section id="top" className="relative overflow-hidden">
        <div className="pointer-events-none absolute -top-40 right-[-10%] h-[520px] w-[520px] rounded-full bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--gold)_16%,transparent),transparent)]" aria-hidden />
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 pb-20 pt-14 md:pt-20 lg:grid-cols-[1.02fr_1fr] lg:gap-14 lg:pb-28">
          <Reveal>
            <p className="eyebrow mb-5">Zenith · CAT 2027 preparation workspace</p>
            <h1 className="text-[40px] font-semibold leading-[1.05] text-fg sm:text-[54px] lg:text-[60px]">
              Your CAT Journey.<br />Your Strategy.<br /><span className="gold-text">Your Zenith.</span>
            </h1>
            <p className="mt-6 max-w-xl text-[17px] leading-relaxed text-fg-2">
              Prepare smarter for CAT 2027 with an intelligent workspace that brings your resources, personalised practice, performance insights and revision strategy together.
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-3">
              {signedIn ? (
                <Button asChild size="lg"><Link to={homeFor(me)}>Continue to Dashboard <ArrowRight /></Link></Button>
              ) : (
                <Button asChild size="lg"><Link to="/signup">Get Started <ArrowRight /></Link></Button>
              )}
              <Button asChild size="lg" variant="secondary"><a href="#features">Explore Features</a></Button>
            </div>
            {!signedIn && (
              <p className="mt-5 text-sm text-fg-3">
                Already preparing with Zenith? <Link to="/login" className="font-semibold text-gold hover:underline">Log in</Link>
              </p>
            )}
          </Reveal>
          <Reveal delay={0.12}><HeroVisual /></Reveal>
        </div>
      </section>

      {/* Introduction */}
      <section className="border-y border-line bg-bg-2">
        <Reveal className="mx-auto max-w-4xl px-5 py-20 text-center">
          <p className="eyebrow mb-4">Why Zenith</p>
          <p className="text-[22px] font-medium leading-relaxed text-fg sm:text-[26px]">
            CAT preparation is usually scattered across PDFs, notebooks, mock portals and spreadsheets. Zenith connects them.{" "}
            <span className="text-fg-2">Your material, your practice and your progress live in one workspace, so every study hour is organised, personalised and guided by your own data.</span>
          </p>
        </Reveal>
      </section>

      {/* Features */}
      <section id="features" className="scroll-mt-20">
        <div className="mx-auto max-w-6xl px-5 py-24">
          <Reveal className="mb-14 max-w-2xl">
            <p className="eyebrow mb-3">Features</p>
            <h2 className="text-3xl font-semibold text-fg sm:text-4xl">Built around how CAT toppers actually prepare</h2>
            <p className="mt-4 text-fg-2">Every feature below is part of the application today, aligned strictly to QA, DILR and VARC.</p>
          </Reveal>
          <div className="grid gap-px overflow-hidden rounded-3xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f, i) => (
              <Reveal key={f.title} delay={(i % 3) * 0.06} className="bg-surface p-7 transition-colors hover:bg-surface-2">
                <f.icon className="size-5 text-gold" aria-hidden />
                <h3 className="mt-5 text-[17px] font-semibold text-fg">{f.title}</h3>
                <p className="mt-2.5 text-sm leading-relaxed text-fg-2">{f.body}</p>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      {/* How it works */}
      <section id="how-it-works" className="scroll-mt-20 border-y border-line bg-bg-2">
        <div className="mx-auto max-w-6xl px-5 py-24">
          <Reveal className="mb-14 max-w-2xl">
            <p className="eyebrow mb-3">How it works</p>
            <h2 className="text-3xl font-semibold text-fg sm:text-4xl">Four stages, one continuous loop</h2>
          </Reveal>
          <ol className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((s, i) => (
              <Reveal key={s.title} delay={i * 0.07}>
                <li className="relative h-full rounded-2xl border border-line bg-surface p-6">
                  <div className="flex items-center justify-between">
                    <span className="grid size-11 place-items-center rounded-xl border border-line-strong bg-surface-2"><s.icon className="size-5 text-gold" aria-hidden /></span>
                    <span className="text-sm font-semibold tabular-nums text-fg-3">0{i + 1}</span>
                  </div>
                  <h3 className="mt-6 font-semibold text-fg">{s.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-fg-2">{s.body}</p>
                </li>
              </Reveal>
            ))}
          </ol>
        </div>
      </section>

      {/* Everything you need */}
      <section id="about" className="scroll-mt-20">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-24 lg:grid-cols-2 lg:items-center">
          <Reveal>
            <p className="eyebrow mb-3">One connected workspace</p>
            <h2 className="text-3xl font-semibold text-fg sm:text-4xl">Everything You Need for Your CAT 2027 Preparation</h2>
            <p className="mt-5 leading-relaxed text-fg-2">
              Zenith is a focused study companion for CAT aspirants. It does not replace full-length mocks on external platforms. It makes the hours between them count: what you read informs what you practise, what you get wrong shapes what you revise, and your daily plan shows what to do next.
            </p>
            <p className="mt-4 leading-relaxed text-fg-2">
              Everything maps to one CAT syllabus taxonomy across QA, DILR and VARC, so your resources, questions, revisions and analytics always speak the same language.
            </p>
          </Reveal>
          <Reveal delay={0.08}>
            <ul className="grid gap-3 sm:grid-cols-2">
              {[
                ["Study resources", "PDFs, scans, notes and documents, searchable and organised by topic."],
                ["Questions", "AI practice and authentic PYQs, every attempt saved and reviewable."],
                ["Preparation plans", "Daily tasks you approve, plus a spaced revision schedule."],
                ["Progress", "Syllabus coverage, mastery, accuracy and time, from real records."],
              ].map(([t, b]) => (
                <li key={t} className="rounded-2xl border border-line bg-surface p-5">
                  <p className="font-semibold text-fg">{t}</p>
                  <p className="mt-1.5 text-sm text-fg-2">{b}</p>
                </li>
              ))}
            </ul>
          </Reveal>
        </div>
      </section>

      {/* CTA */}
      <section className="px-5 pb-24">
        <Reveal className="relative mx-auto max-w-5xl overflow-hidden rounded-[28px] border border-line-strong bg-surface px-8 py-16 text-center sm:px-16">
          <div className="pointer-events-none absolute inset-x-0 -top-24 mx-auto h-56 w-[70%] rounded-full bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--gold)_22%,transparent),transparent)]" aria-hidden />
          <h2 className="relative text-3xl font-semibold text-fg sm:text-[40px]">Your next milestone starts today.</h2>
          <p className="relative mx-auto mt-4 max-w-xl text-fg-2">Set your CAT 2027 target, upload your first resource and generate a practice set in minutes.</p>
          <div className="relative mt-8 flex justify-center">
            {signedIn ? (
              <Button asChild size="lg"><Link to={homeFor(me)}>Continue to Dashboard <ArrowRight /></Link></Button>
            ) : (
              <Button asChild size="lg"><Link to="/signup">Start Your Preparation <ArrowRight /></Link></Button>
            )}
          </div>
        </Reveal>
      </section>
    </PublicPage>
  );
}
