import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, BookOpenCheck, CheckCircle2, Download, Eye, Layers, ListTree, Loader2, Pencil, RefreshCw, RotateCcw, ScanText, Sparkles, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { del, get, post, put } from "@/lib/api";
import { syncLibrary } from "@/lib/sync";
import type { Resource } from "@/lib/types";
import { PROCESSING, cn, fmtDateTime, formatBytes, STATUS_LABEL } from "@/lib/utils";
import { useTopicLabel } from "@/lib/hooks";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, Dialog, EmptyState, Skeleton, Spinner, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/misc";
import { KindIcon, openResource, statusTone } from "./Resources";

interface Detail extends Resource {
  pages: { page: number; method: string; status: string; confidence: number | null; chars: number; content_type: string | null; error: string | null }[];
  stuck?: boolean;
  chapters: { heading: string; page: number }[];
  jobs: { id: string; status: string; stage: string; attempts: number; log: { at: string; stage: string; msg: string }[]; created_at: string; finished_at: string | null }[];
}
interface Chunk { id: string; ordinal: number; pages: [number, number]; heading: string | null; subject: string | null; topic_code: string | null; topic: string | null; confidence: number | null; in_scope: boolean; preview: string;
  concepts?: { id: string; name: string }[]; structure?: { questions?: number; formulas?: number } }

const DOC_STAGES = ["queued", "extracting", "ocr_processing", "structuring", "embedding", "indexing", "completed"];
const IMAGE_STAGES = ["queued", "preprocessing", "ocr_processing", "extracting", "structuring", "embedding", "indexing", "completed"];
const METHOD_LABEL: Record<string, string> = {
  digital: "text extraction", text: "text extraction", ocr: "OCR", handwriting: "handwriting OCR", math_ocr: "math OCR", ai_vision: "AI transcription",
  corrected: "your correction", none: "no engine",
};
const CONTENT_LABEL: Record<string, string> = { printed: "Printed text", handwriting: "Handwriting", math: "Mathematics", table: "Table", mixed: "Mixed content", empty: "No text found" };

interface PageOut { page: number; method: string; status: string; confidence: number | null; text: string; content_type: string | null;
  lines: { text: string; conf: number | null; kind: string; flag?: boolean }[]; original_text: string | null; error: string | null;
  blocks?: { kind: string; text: string; number?: number; options?: string[] }[]; ocr_meta?: { notes?: string[]; readable_share?: number } }

function PageReview({ r, page, canImage, onRetry, retrying }: { r: Detail; page: number; canImage: boolean; onRetry: () => void; retrying: boolean }) {
  const qc = useQueryClient();
  const { data, isPending } = useQuery({ queryKey: ["page", r.id, page], queryFn: () => get<PageOut>(`/resources/${r.id}/pages/${page}`) });
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [showOriginal, setShowOriginal] = useState(false);
  useEffect(() => { setEditing(false); setShowOriginal(false); }, [page]);
  const save = useMutation({
    mutationFn: () => put<Detail>(`/resources/${r.id}/pages/${page}`, { text: draft }),
    onSuccess: (d) => {
      qc.setQueryData(["resource", r.id], d);
      qc.invalidateQueries({ queryKey: ["page", r.id, page] });
      qc.invalidateQueries({ queryKey: ["chunks", r.id] });
      qc.invalidateQueries({ queryKey: ["resources"] });
      setEditing(false);
      toast.success(d.status === "completed" ? "Saved. The file is now complete and searchable." : "Saved and re-indexed.");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const weak = (data?.lines ?? []).filter((l) => l.flag ?? (l.conf != null && l.conf < 0.75));
  return (
    <div className="grid min-h-[420px] gap-4 xl:grid-cols-2">
      <figure className="min-w-0">
        <figcaption className="mb-2 flex items-center justify-between text-xs text-fg-3">
          <span>Original, page {page}</span>
          {canImage && <a href={`/api/v1/resources/${r.id}/pages/${page}/image`} target="_blank" rel="noopener" className="text-gold hover:underline">Open full size</a>}
        </figcaption>
        {canImage ? (
          <div className="max-h-[70vh] overflow-auto rounded-xl border border-line bg-white scrollbar-thin">
            <img src={`/api/v1/resources/${r.id}/pages/${page}/image`} alt={`Original page ${page} of ${r.display_name}`} className="w-full" loading="lazy" />
          </div>
        ) : <p className="rounded-xl border border-line bg-surface-2 p-4 text-sm text-fg-2">No page image is available for this file type.</p>}
      </figure>
      <div className="flex min-w-0 flex-col">
        {isPending || !data ? <div className="grid h-40 place-items-center"><Spinner /></div> : (
          <>
            <div className="mb-2 flex min-h-8 flex-wrap items-center gap-2 text-xs text-fg-3">
              <span>Read with {METHOD_LABEL[data.method] ?? data.method}{data.confidence != null && data.status !== "corrected" ? ` · confidence ${(data.confidence * 100).toFixed(0)}%` : ""}</span>
              {data.content_type && <Badge>{CONTENT_LABEL[data.content_type] ?? data.content_type}</Badge>}
              {data.status === "corrected" && <Badge tone="success"><CheckCircle2 className="size-3" /> Corrected by you</Badge>}
              {data.status === "low_confidence" && <Badge tone="warning">Low confidence</Badge>}
              {data.status === "failed" && <Badge tone="danger">Not read</Badge>}
              <span className="ml-auto flex gap-1">
                {data.original_text != null && !editing && (
                  <Button variant="ghost" size="sm" onClick={() => setShowOriginal((v) => !v)}><RotateCcw /> {showOriginal ? "Show corrected" : "Show OCR output"}</Button>
                )}
                {!editing && !data.text && <Button variant="secondary" size="sm" loading={retrying} onClick={onRetry}><RefreshCw /> Read again</Button>}
                {!editing && <Button variant="ghost" size="sm" onClick={() => { setDraft(data.text); setEditing(true); }}><Pencil /> {data.text ? "Correct text" : "Edit text"}</Button>}
              </span>
            </div>
            {data.error && <p className="mb-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-fg-2">{data.error}</p>}
            {!!data.ocr_meta?.notes?.length && data.status !== "corrected" && <p className="mb-2 text-xs text-fg-3">{data.ocr_meta.notes.join(" ")}</p>}
            {!!data.blocks?.length && data.status !== "corrected" && !editing && (
              <p className="mb-2 flex flex-wrap gap-1.5 text-xs">
                {(["question", "formula", "heading", "worked"] as const).map((k) => {
                  const n = data.blocks!.filter((b) => b.kind === k).length;
                  return n ? <Badge key={k}>{n} {({ question: n === 1 ? "question" : "questions", formula: n === 1 ? "formula" : "formulas", heading: n === 1 ? "heading" : "headings", worked: "worked solutions" })[k]}</Badge> : null;
                })}
                {data.blocks.some((b) => b.options?.length) && <Badge>options kept with their questions</Badge>}
              </p>
            )}
            {editing ? (
              <>
                <Textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={18} className="min-h-[50vh] font-mono text-sm leading-relaxed" aria-label={`Text of page ${page}`} autoFocus />
                <div className="mt-2 flex items-center justify-end gap-2">
                  <p className="mr-auto text-xs text-fg-3">Write maths as plain text or LaTeX, for example x^2 or {"$\\frac{a}{b}$"}.</p>
                  <Button variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
                  <Button loading={save.isPending} onClick={() => save.mutate()}>Save and re-index</Button>
                </div>
              </>
            ) : showOriginal ? (
              <pre className="max-h-[70vh] min-h-40 overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-surface-2 p-4 font-sans text-sm leading-relaxed text-fg-3 scrollbar-thin">{data.original_text || "OCR found no text on this page."}</pre>
            ) : data.lines.length && data.status !== "corrected" ? (
              <div className="max-h-[70vh] min-h-40 overflow-auto rounded-xl border border-line bg-surface-2 p-4 text-sm leading-relaxed scrollbar-thin">
                <pre className="whitespace-pre-wrap font-sans text-fg-2">{data.text}</pre>
                {weak.length > 0 && (
                  <div className="mt-4 border-t border-line pt-3">
                    <p className="mb-1.5 text-xs font-semibold text-warning">{weak.length} {weak.length === 1 ? "line was" : "lines were"} hard to read. The rest of the page is indexed; check these against the image if you like:</p>
                    <ul className="grid gap-1">
                      {weak.slice(0, 40).map((l, i) => <li key={i} className="flex gap-2 text-xs"><span className="w-9 shrink-0 tabular-nums text-fg-3">{Math.round((l.conf ?? 0) * 100)}%</span><span className="text-fg">{l.text}</span></li>)}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <pre className="max-h-[70vh] min-h-40 overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-surface-2 p-4 font-sans text-sm leading-relaxed text-fg-2 scrollbar-thin">{data.text || "No text was found on this page. The reason is shown above. Use Read again to run recognition once more."}</pre>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default function ResourceDetail() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [page, setPage] = useState<number | null>(null);
  const [tab, setTab] = useState<string | null>(null);
  const initialTab = useRef<string | null>(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const topicLabel = useTopicLabel();
  const topicName = (code: string) => topicLabel(code).split(" › ").pop();
  const { data: r, isLoading, error } = useQuery({
    queryKey: ["resource", id], queryFn: () => get<Detail>(`/resources/${id}`),
    refetchInterval: (q) => (q.state.data && PROCESSING.has(q.state.data.status) ? 3000 : false),
  });
  const chunks = useQuery({ queryKey: ["chunks", id], queryFn: () => get<Chunk[]>(`/resources/${id}/chunks`), enabled: !!r && !PROCESSING.has(r.status) });
  const reprocess = useMutation({
    mutationFn: () => post(`/resources/${id}/reprocess`),
    onSuccess: () => { toast.success("Processing restarted"); void syncLibrary(qc); },
    onError: (e: Error) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => del(`/resources/${id}`),
    onSuccess: () => {
      toast.success("File deleted");
      nav("/resources");
      for (const k of ["resource", "chunks", "page"]) qc.removeQueries({ queryKey: [k, id] }); // gone, so it is not asked for again
      void syncLibrary(qc);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  if (isLoading) return <div className="grid gap-4"><Skeleton className="h-20" /><Skeleton className="h-96" /></div>;
  if (error || !r) return <EmptyState icon={AlertTriangle} title="File not found" action={<Button asChild variant="secondary"><Link to="/resources">Back to resources</Link></Button>} />;

  const processing = PROCESSING.has(r.status);
  const STAGES = r.kind === "image" ? IMAGE_STAGES : DOC_STAGES;
  const stageIdx = STAGES.indexOf(r.status === "uploaded" ? "queued" : r.status);
  const review = r.status === "needs_review";
  const problemPages = [...r.failed_pages, ...r.low_confidence_pages].sort((a, b) => a - b);
  const shownPage = page ?? (r.pages.length ? (problemPages[0] ?? r.pages[0].page) : null);
  // The starting tab is chosen once from the first load, so saving a correction (which changes the status) does not switch tabs.
  if (initialTab.current === null) initialTab.current = review ? "pages" : "overview";
  const activeTab = tab ?? initialTab.current;
  const canImage = r.kind === "image" || r.kind === "pdf";
  const subjects = Object.entries(r.classification?.subjects ?? {});
  const conceptsFound = r.classification?.concepts ?? [];
  const structure = r.classification?.structure;
  const job = r.jobs[0];

  return (
    <div>
      <Link to="/resources" className="mb-4 inline-flex items-center gap-1.5 text-sm text-fg-2 hover:text-fg"><ArrowLeft className="size-4" /> All resources</Link>
      <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex min-w-0 items-start gap-3">
          <div className="grid size-11 shrink-0 place-items-center rounded-xl border border-line bg-surface-2"><KindIcon kind={r.kind} className="size-5" /></div>
          <div className="min-w-0">
            <h1 className="break-words text-xl font-semibold text-fg sm:text-2xl">{r.display_name}</h1>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-fg-3">
              <span>{r.filename}</span><span>· {formatBytes(r.size_bytes)}</span>{r.page_count ? <span>· {r.page_count} pages</span> : null}<span>· uploaded {fmtDateTime(r.created_at)}</span>
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge tone={statusTone(r.status)}>{processing && <Loader2 className="size-3 animate-spin" />}{STATUS_LABEL[r.status] ?? r.status}</Badge>
              {r.scope === "outside_scope" && <Badge tone="warning">Outside CAT scope</Badge>}
              {r.scope === "mixed" && <Badge>Partly outside CAT scope</Badge>}
              {r.ocr_status && r.ocr_status !== "not_required" && <Badge tone={r.ocr_status === "unavailable" ? "warning" : "neutral"}>OCR: {r.ocr_status.replace("_", " ")}</Badge>}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {r.kind !== "docx" && <Button variant="secondary" onClick={() => openResource(r.id, true)}><Eye /> Preview</Button>}
          <Button variant="secondary" onClick={() => openResource(r.id, false)}><Download /> Download</Button>
          {(!processing || r.stuck) && <Button variant="secondary" loading={reprocess.isPending} onClick={() => reprocess.mutate()}><RefreshCw /> {r.status === "failed" || r.stuck ? "Retry processing" : "Reprocess"}</Button>}
          {(r.status === "completed" || (review && (r.classification?.total_chunks ?? 0) > 0)) && <Button onClick={() => nav(`/practice-generator?resource=${r.id}`)}><Sparkles /> Practise from this</Button>}
          <Button variant="ghost" size="icon" aria-label="Delete file" onClick={() => setConfirmDel(true)}><Trash2 /></Button>
        </div>
      </div>

      {processing && (
        <Card className="mb-6 p-5">
          <p className="text-sm font-semibold text-fg">Processing</p>
          {r.stuck && <p className="mt-1 text-sm text-warning">No progress for over 20 minutes. The server may have restarted while this file was being processed. Use Retry processing.</p>}
          {r.status_detail && <p className="mt-1 text-sm text-fg-2">{r.status_detail}</p>}
          <ol className={cn("mt-4 grid grid-cols-4 gap-2", STAGES.length === 8 ? "sm:grid-cols-8" : "sm:grid-cols-7")}>
            {STAGES.map((s, i) => (
              <li key={s} className="text-center">
                <div className={cn("h-1 rounded-full", i < stageIdx ? "bg-gold" : i === stageIdx ? "animate-pulse bg-gold/60" : "bg-surface-2")} />
                <p className={cn("mt-2 text-[11px]", i <= stageIdx ? "text-fg" : "text-fg-3")}>{STATUS_LABEL[s]}</p>
              </li>
            ))}
          </ol>
        </Card>
      )}

      {(r.status === "failed" || review) && (
        <div className={cn("mb-6 flex gap-3 rounded-2xl border p-4 text-sm", r.status === "failed" ? "border-danger/40 bg-danger/10" : "border-warning/40 bg-warning/10")}>
          <AlertTriangle className={cn("size-5 shrink-0", r.status === "failed" ? "text-danger" : "text-warning")} />
          <div className="text-fg-2">
            <p className="font-semibold text-fg">{r.status === "failed" ? "Processing failed" : "Partly read"}</p>
            <p className="mt-1">{r.status_detail || r.error || "Some pages could not be read reliably."}</p>
            {review && (r.classification?.total_chunks ?? 0) > 0 && <p className="mt-1">Everything that was readable is indexed and can be used for practice. Flagged pages are listed below if you want to check them.</p>}
          </div>
        </div>
      )}

      <Tabs value={activeTab} onValueChange={setTab}>
        <TabsList className="mb-5">
          <TabsTrigger value="overview">Syllabus mapping</TabsTrigger>
          <TabsTrigger value="pages">{review ? `Pages (${problemPages.length} flagged)` : `Pages (${r.pages.length})`}</TabsTrigger>
          <TabsTrigger value="chunks">Indexed sections</TabsTrigger>
          <TabsTrigger value="log">Processing log</TabsTrigger>
        </TabsList>

        <TabsContent value="overview">
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title="Detected CAT topics" icon={Layers} description="Mapped automatically to the Zenith CAT taxonomy. Sections with no syllabus match are marked outside scope and never used for practice." />
              <div className="px-5 pb-5 pt-4">
                {subjects.length ? subjects.map(([s, info]) => (
                  <div key={s} className="mb-4 last:mb-0">
                    <p className="flex items-center gap-2 text-sm font-semibold text-fg"><Badge tone="gold">{s}</Badge> {info.count} {info.count === 1 ? "section" : "sections"}</p>
                    <ul className="mt-2 grid gap-1.5">
                      {Object.entries(info.chapters).sort((a, b) => b[1].count - a[1].count).map(([code, c]) => (
                        <li key={code} className="text-sm">
                          <div className="flex justify-between"><span className="text-fg-2">{c.name}</span><span className="tabular-nums text-fg-3">{c.count}</span></div>
                          {c.subtopics && <p className="mt-0.5 text-xs text-fg-3">{Object.keys(c.subtopics).map((t) => topicName(t)).join(" · ")}</p>}
                        </li>
                      ))}
                    </ul>
                  </div>
                )) : <p className="text-sm text-fg-2">{processing ? "Available once processing finishes." : "No CAT topics were detected in this file."}</p>}
              </div>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader title="Concepts covered" icon={BookOpenCheck}
                description={structure ? `Found ${structure.questions} ${structure.questions === 1 ? "question" : "questions"}, ${structure.formulas} ${structure.formulas === 1 ? "formula" : "formulas"} and ${structure.worked} worked ${structure.worked === 1 ? "solution" : "solutions"}. The AI Practice Generator uses these concepts and cites the page.` : undefined} />
              <div className="px-5 pb-5 pt-4">
                {conceptsFound.length ? (
                  <ul className="grid gap-2 sm:grid-cols-2">
                    {conceptsFound.map((c) => (
                      <li key={c.id} className="flex items-start justify-between gap-3 rounded-lg border border-line px-3 py-2 text-sm">
                        <span><span className="text-fg">{c.name}</span><span className="block text-xs text-fg-3">{c.topic_name}</span></span>
                        <button className="shrink-0 text-xs text-gold hover:underline" onClick={() => { setPage(c.pages[0]); setTab("pages"); }}>
                          {c.pages.length === 1 ? `p. ${c.pages[0]}` : `pp. ${c.pages.slice(0, 4).join(", ")}${c.pages.length > 4 ? "…" : ""}`}
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-sm text-fg-2">{processing ? "Available once processing finishes." : "No specific CAT concepts were recognised. Topic-level mapping is shown above."}</p>}
              </div>
            </Card>
            <Card>
              <CardHeader title="Detected headings" icon={ListTree} />
              <ul className="max-h-96 overflow-y-auto px-5 pb-5 pt-3 scrollbar-thin">
                {r.chapters.length ? r.chapters.map((c, i) => (
                  <li key={i} className="flex justify-between gap-3 border-b border-line py-2 text-sm last:border-0">
                    <span className="text-fg">{c.heading}</span>
                    <button className="shrink-0 text-xs text-gold hover:underline" onClick={() => { setPage(c.page); setTab("pages"); }}>p. {c.page}</button>
                  </li>
                )) : <li className="text-sm text-fg-2">No headings detected.</li>}
              </ul>
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="pages">
          <Card className="p-5">
            {r.pages.length ? (
              <div className={cn("grid gap-5", r.pages.length > 1 && "lg:grid-cols-[160px_minmax(0,1fr)]")}>
                {r.pages.length > 1 && (
                  <ul className="flex max-h-[70vh] flex-row gap-1 overflow-auto lg:flex-col scrollbar-thin" aria-label="Pages">
                    {r.pages.map((p) => (
                      <li key={p.page}>
                        <button onClick={() => setPage(p.page)} aria-current={shownPage === p.page ? "true" : undefined}
                          className={cn("flex w-full items-center justify-between gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-left text-sm", shownPage === p.page ? "bg-surface-2 text-gold" : "text-fg-2 hover:text-fg")}>
                          <span>Page {p.page}</span>
                          <span className="flex items-center gap-1">
                            {p.method !== "digital" && p.method !== "text" && <ScanText className="size-3.5 text-fg-3" aria-label="Read with OCR" />}
                            {p.status === "corrected" && <CheckCircle2 className="size-3.5 text-success" aria-label="Corrected" />}
                            {(p.status === "low_confidence" || p.status === "failed") && <AlertTriangle className={cn("size-3.5", p.status === "failed" ? "text-danger" : "text-warning")} aria-label={p.status === "failed" ? "Not read" : "Low confidence"} />}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                {shownPage != null && <PageReview r={r} page={shownPage} canImage={canImage} onRetry={() => reprocess.mutate()} retrying={reprocess.isPending} />}
              </div>
            ) : <p className="text-sm text-fg-2">{processing ? "Pages appear once extraction finishes." : "No pages were extracted."}</p>}
          </Card>
        </TabsContent>

        <TabsContent value="chunks">
          <Card>
            {chunks.isLoading ? <div className="p-5"><Spinner /></div> : chunks.data?.length ? (
              <ul className="divide-y divide-line">
                {chunks.data.map((c) => (
                  <li key={c.id} className="px-5 py-4">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="text-fg-3">#{c.ordinal + 1} · pages {c.pages[0]}{c.pages[1] !== c.pages[0] ? `–${c.pages[1]}` : ""}</span>
                      {c.subject && <Badge>{c.subject}</Badge>}
                      {c.topic && <Badge tone="gold">{c.topic}</Badge>}
                      {!c.in_scope && <Badge tone="warning">Outside CAT scope</Badge>}
                      {c.confidence != null && c.topic && <span className="text-fg-3">match {(c.confidence * 100).toFixed(0)}%</span>}
                      {!!c.structure?.questions && <span className="text-fg-3">· {c.structure.questions} {c.structure.questions === 1 ? "question" : "questions"}</span>}
                      {c.concepts?.slice(0, 3).map((k) => <Badge key={k.id}>{k.name}</Badge>)}
                    </div>
                    {c.heading && <p className="mt-1.5 text-sm font-medium text-fg">{c.heading}</p>}
                    <p className="mt-1 line-clamp-3 text-sm text-fg-2">{c.preview}</p>
                  </li>
                ))}
              </ul>
            ) : <EmptyState icon={Layers} title={processing ? "Indexing in progress" : "No indexed sections"} />}
          </Card>
        </TabsContent>

        <TabsContent value="log">
          <Card className="p-5">
            {job ? (
              <>
                <p className="text-sm text-fg-2">Latest run: <span className="text-fg">{job.status}</span> · attempt {job.attempts} · started {fmtDateTime(job.created_at)}{job.finished_at ? ` · finished ${fmtDateTime(job.finished_at)}` : ""}</p>
                <ol className="mt-4 grid gap-2 border-l border-line pl-4">
                  {job.log.map((l, i) => (
                    <li key={i} className="text-sm"><span className="text-xs text-fg-3">{fmtDateTime(l.at)} · {STATUS_LABEL[l.stage] ?? l.stage}</span><p className="text-fg-2">{l.msg}</p></li>
                  ))}
                </ol>
              </>
            ) : <p className="text-sm text-fg-2">No processing runs yet.</p>}
          </Card>
        </TabsContent>
      </Tabs>

      <Dialog open={confirmDel} onOpenChange={setConfirmDel} title="Delete this file?"
        description="The file, its extracted text and its search index will be permanently removed. Practice sessions you already generated are kept. This cannot be undone."
        footer={<><Button variant="ghost" onClick={() => setConfirmDel(false)}>Cancel</Button><Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}><Trash2 /> Delete permanently</Button></>} />
    </div>
  );
}
