import { memo, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowDown, ArrowUp, CheckCircle2, CloudOff, Combine, Download, Eye, File, FileImage, FileText, Folder, FolderInput, FolderPlus, HardDrive, Hourglass, Loader2,
  MoreHorizontal, Pencil, RefreshCw, Search, SearchX, Trash2, UploadCloud, X,
} from "lucide-react";
import * as Menu from "@radix-ui/react-dropdown-menu";
import { toast } from "sonner";
import { del, get, patch, post, qs } from "@/lib/api";
import { syncLibrary } from "@/lib/sync";
import { resourcesQuery, foldersQuery, storageQuery, RESOURCE_PAGE_SIZE } from "@/lib/pageData";
import type { Resource, ResourcePage } from "@/lib/types";
import { forgetUpload, resumableIds } from "@/lib/upload";
import { ACCEPT, addFiles, cancel, clearFinished, dismiss, onUploaded, retry, useUploadJobs, type UploadJob } from "@/lib/uploadQueue";
import { PROCESSING, cn, fmtDateTime, formatBytes, STATUS_LABEL, SUBJECTS } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { Badge, Card, Dialog, EmptyState, PageHeader, Progress, Skeleton, type Tone } from "@/components/ui/misc";

interface FolderT { id: string; name: string; parent_id: string | null; count: number }
interface UnfinishedT { upload_id: string; filename: string; size_bytes: number; progress: number }
interface StorageT { used_bytes: number; reserved_bytes: number; quota_bytes: number; max_file_bytes: number; file_count: number; by_kind: Record<string, number> }

const KIND_LABEL: Record<string, string> = { pdf: "PDF", docx: "Word", txt: "Text", image: "Image" };

export function statusTone(s: string): Tone {
  if (s === "completed") return "success";
  if (s === "failed") return "danger";
  if (s === "needs_review") return "warning";
  return "info";
}
export function KindIcon({ kind, className }: { kind: string; className?: string }) {
  const I = kind === "image" ? FileImage : kind === "pdf" || kind === "docx" ? FileText : File;
  return <I className={cn("size-4 text-gold-muted", className)} aria-hidden />;
}
export async function openResource(id: string, inline: boolean) {
  try {
    const { url } = await get<{ url: string }>(`/resources/${id}/url${qs({ disposition: inline ? "inline" : "attachment" })}`);
    if (inline) window.open(url, "_blank", "noopener");
    else {
      const a = document.createElement("a"); // a download link, so a failed download can never replace the app
      a.href = url;
      a.download = "";
      a.click();
    }
  } catch (e) {
    toast.error((e as Error).message);
  }
}

function subjectsOf(r: Resource) {
  return Object.keys(r.classification?.subjects ?? {});
}

export default function Resources() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const fileInput = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [folder, setFolder] = useState<string>("");
  const [kind, setKind] = useState("");
  const [subject, setSubject] = useState("");
  const [sort, setSort] = useState("newest");
  const [page, setPage] = useState(1);
  const [dragging, setDragging] = useState(false);
  const [renaming, setRenaming] = useState<Resource | null>(null);
  const [moving, setMoving] = useState<Resource | null>(null);
  const [deleting, setDeleting] = useState<Resource | null>(null);
  const [newFolder, setNewFolder] = useState(false);
  const [folderEdit, setFolderEdit] = useState<FolderT | null>(null);
  const nav = useNavigate();
  const [picked, setPicked] = useState<Resource[]>([]); // images chosen for combining, in the order they were ticked
  const [combining, setCombining] = useState(false);
  const togglePick = (r: Resource) => setPicked((cur) => (cur.some((x) => x.id === r.id) ? cur.filter((x) => x.id !== r.id) : [...cur, r]));

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => setPage(1), [debounced, folder, kind, subject, sort]);
  useEffect(() => {
    if (params.get("upload")) {
      fileInput.current?.click();
      params.delete("upload");
      setParams(params, { replace: true });
    }
  }, [params, setParams]);

  const filtersActive = !!(debounced || kind || subject);
  const list = useQuery({
    ...resourcesQuery<ResourcePage>({ q: debounced, folder, kind, subject, sort, page }),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => ((query.state.data?.processing_total ?? 0) > 0 ? 4000 : false),
  });
  const folders = useQuery(foldersQuery<FolderT[]>());
  const storage = useQuery(storageQuery<StorageT>());

  // A finished upload refreshes the list, and clears any filter that would hide the new file.
  const filterRef = useRef({ kind, subject, q: debounced });
  filterRef.current = { kind, subject, q: debounced };
  useEffect(() => onUploaded((job) => {
    const r = job.resource;
    const f = filterRef.current;
    if (r && (f.kind && f.kind !== r.kind || f.subject || f.q)) {
      setKind(""); setSubject(""); setQ(""); setDebounced("");
      toast.info(`Filters cleared so you can see ${r.display_name}.`);
    }
    if (job.duplicate) toast.info(`${job.file.name} is already in your library, so it was not stored twice.`);
    void syncLibrary(qc);
  }), [qc]);

  const refresh = () => {
    void syncLibrary(qc);
  };
  const clearFilters = () => { setQ(""); setDebounced(""); setKind(""); setSubject(""); };

  function startUploads(files: FileList | File[]) {
    const target = folder && folder !== "root" ? folder : null;
    const { skipped } = addFiles(Array.from(files), target, storage.data?.max_file_bytes);
    if (skipped.length) toast.info(`${skipped.join(", ")} ${skipped.length === 1 ? "is" : "are"} already uploading.`);
  }

  const reprocess = useMutation({
    mutationFn: (id: string) => post(`/resources/${id}/reprocess`),
    onSuccess: () => { toast.success("Processing restarted"); refresh(); },
    onError: (e: Error) => toast.error(e.message),
  });

  const st = storage.data;
  const usedPct = st ? ((st.used_bytes + st.reserved_bytes) / st.quota_bytes) * 100 : 0;
  const data = list.data;
  const items = data?.items ?? [];
  const pages = data ? Math.max(1, Math.ceil(data.total / RESOURCE_PAGE_SIZE)) : 1;
  const folderName = folders.data?.find((f) => f.id === folder)?.name;
  const chips = [
    debounced && { label: `“${debounced}”`, clear: () => { setQ(""); setDebounced(""); } },
    kind && { label: KIND_LABEL[kind] ?? kind, clear: () => setKind("") },
    subject && { label: subject, clear: () => setSubject("") },
  ].filter(Boolean) as { label: string; clear: () => void }[];

  const openPicker = () => fileInput.current?.click();

  return (
    <div
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDragging(true); } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false); }}
      onDrop={(e) => { e.preventDefault(); setDragging(false); if (e.dataTransfer.files.length) startUploads(e.dataTransfer.files); }}
    >
      <PageHeader eyebrow="Learning" title="My Resources" description="Upload notes, books, question sets and photos of handwritten notes. Zenith reads the text, maps it to the CAT syllabus and uses it to ground your AI practice." />
      <input ref={fileInput} type="file" multiple accept={ACCEPT} className="sr-only" aria-label="Choose files to upload"
        onChange={(e) => { if (e.target.files) startUploads(e.target.files); e.target.value = ""; }} />

      <Card className="mb-6 flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:gap-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-fg"><HardDrive className="size-4 text-gold" /> Storage</div>
        <div className="min-w-0 flex-1">
          {st ? (
            <>
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-sm">
                <p className="text-fg"><span className="font-semibold tabular-nums">{formatBytes(st.used_bytes)}</span> <span className="text-fg-3">of {formatBytes(st.quota_bytes)} used</span> <span className="text-fg-3">·</span> <span className="font-semibold tabular-nums">{formatBytes(Math.max(0, st.quota_bytes - st.used_bytes - st.reserved_bytes))}</span> <span className="text-fg-3">remaining</span></p>
                <p className="text-xs text-fg-3">{st.file_count} {st.file_count === 1 ? "file" : "files"} · up to {formatBytes(st.max_file_bytes)} each{st.reserved_bytes ? ` · ${formatBytes(st.reserved_bytes)} reserved by uploads in progress` : ""}</p>
              </div>
              <Progress className="mt-2" value={usedPct} tone={usedPct > 90 ? "danger" : "gold"} label="Storage used" />
            </>
          ) : <Skeleton className="h-9" />}
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
        <aside className="flex flex-col gap-3">
          <Card className="p-2">
            <p className="px-3 pb-1 pt-2 text-xs font-semibold uppercase tracking-wide text-fg-3">Folders</p>
            <nav aria-label="Folders" className="flex gap-1 overflow-x-auto lg:flex-col lg:overflow-visible">
              <button onClick={() => setFolder("")} aria-current={folder === "" ? "true" : undefined}
                className={cn("flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-left text-sm", folder === "" ? "bg-surface-2 text-gold" : "text-fg-2 hover:text-fg")}>
                <Folder className="size-4" /> All files
              </button>
              {folders.data?.map((f) => (
                <div key={f.id} className={cn("group flex shrink-0 items-center rounded-lg", folder === f.id ? "bg-surface-2" : "")}>
                  <button onClick={() => setFolder(f.id)} aria-current={folder === f.id ? "true" : undefined}
                    className={cn("flex min-w-0 flex-1 items-center gap-2 px-3 py-2 text-left text-sm", folder === f.id ? "text-gold" : "text-fg-2 hover:text-fg")}>
                    <Folder className="size-4 shrink-0" /> <span className="truncate">{f.name}</span><span className="ml-auto pl-2 text-xs tabular-nums text-fg-3">{f.count}</span>
                  </button>
                  <button aria-label={`Edit folder ${f.name}`} onClick={() => setFolderEdit(f)} className="mr-1 rounded-md p-1.5 text-fg-3 opacity-0 hover:text-fg focus:opacity-100 group-hover:opacity-100"><Pencil className="size-3.5" /></button>
                </div>
              ))}
            </nav>
          </Card>
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-1">
            <Button variant="secondary" onClick={() => setNewFolder(true)}><FolderPlus /> New folder</Button>
            <Button onClick={openPicker}><UploadCloud /> Upload files</Button>
          </div>
          {folderName && <p className="px-1 text-xs text-fg-3">New uploads go to <span className="text-fg-2">{folderName}</span>.</p>}
        </aside>

        <div className="min-w-0">
          <UploadPanel dragging={dragging} onPick={openPicker} statusOf={(id) => items.find((r) => r.id === id)?.status} />

          <div className="mb-3 grid gap-2 sm:grid-cols-3 xl:grid-cols-[auto_auto_auto_minmax(0,1fr)]">
            <div className="relative sm:col-span-3 xl:order-last xl:col-span-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-fg-3" />
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search files" className="pl-10" aria-label="Search files" />
            </div>
            <Select aria-label="File type" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All types</option>{Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
            <Select aria-label="Subject" value={subject} onChange={(e) => setSubject(e.target.value)}><option value="">All subjects</option>{SUBJECTS.map((s) => <option key={s.code} value={s.code}>{s.code}</option>)}</Select>
            <Select aria-label="Sort" value={sort} onChange={(e) => setSort(e.target.value)}><option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="name">Name</option><option value="size">Largest</option></Select>
          </div>
          <div className="mb-3 flex min-h-7 flex-wrap items-center gap-2 text-xs text-fg-3" aria-live="polite">
            {data && <span className="tabular-nums">{data.total} {data.total === 1 ? "file" : "files"}{folderName ? ` in ${folderName}` : ""}</span>}
            {chips.map((c) => (
              <button key={c.label} onClick={c.clear} className="inline-flex items-center gap-1 rounded-full border border-line bg-surface-2 px-2.5 py-1 text-fg-2 hover:text-fg" aria-label={`Remove filter ${c.label}`}>
                {c.label} <X className="size-3" />
              </button>
            ))}
            {chips.length > 0 && <button onClick={clearFilters} className="font-semibold text-gold hover:underline">Clear filters</button>}
            {list.isFetching && !list.isPending && <Loader2 className="ml-auto size-3.5 animate-spin text-fg-3" aria-label="Refreshing" />}
          </div>

          <Card className="overflow-hidden">
            {list.isPending ? (
              <div className="divide-y divide-line">{[0, 1, 2, 3].map((i) => <div key={i} className="flex h-16 items-center gap-3 px-4"><Skeleton className="size-5" /><Skeleton className="h-4 flex-1" /><Skeleton className="h-5 w-24" /></div>)}</div>
            ) : list.isError && !data ? (
              <EmptyState icon={CloudOff} title="Your files could not be loaded" description={(list.error as Error).message || "The server did not respond. Your files are safe."}
                action={<Button variant="secondary" onClick={() => list.refetch()}><RefreshCw /> Try again</Button>} />
            ) : items.length ? (
              <ul className="divide-y divide-line">
                {items.map((r) => (
                  <ResourceRow key={r.id} r={r} onRename={setRenaming} onMove={setMoving} onDelete={setDeleting} onReprocess={reprocess.mutate}
                    picked={picked.some((x) => x.id === r.id)} onPick={r.kind === "image" ? togglePick : undefined} />
                ))}
              </ul>
            ) : data?.library_total === 0 ? (
              <EmptyState icon={UploadCloud} title="Your library is empty"
                description="Drop PDF, Word, text or image files anywhere on this page, or choose them from your device. Photos of handwritten notes are read with OCR."
                action={<Button onClick={openPicker}><UploadCloud /> Upload files</Button>} />
            ) : (data?.processing_total ?? 0) > 0 && subject ? (
              <EmptyState icon={Hourglass} title={`${data!.processing_total} ${data!.processing_total === 1 ? "file is" : "files are"} still being processed`}
                description="They will appear here when processing finishes. This list refreshes on its own."
                action={<Button variant="secondary" onClick={clearFilters}>Show all files</Button>} />
            ) : filtersActive ? (
              <EmptyState icon={SearchX} title="No files match these filters" description="Try a different search, or clear the filters to see everything in this folder."
                action={<Button variant="secondary" onClick={clearFilters}>Clear filters</Button>} />
            ) : (
              <EmptyState icon={Folder} title={`${folderName ?? "This folder"} is empty`} description="Upload files while this folder is selected, or move files here from their menu."
                action={<Button onClick={openPicker}><UploadCloud /> Upload files</Button>} />
            )}
          </Card>
          {picked.length > 0 && (
            <div className="sticky bottom-4 z-20 mt-3 flex flex-wrap items-center gap-3 rounded-xl border border-gold/40 bg-surface px-4 py-2.5 text-sm shadow-lg shadow-black/40" role="status">
              <span className="text-fg">{picked.length} {picked.length === 1 ? "image" : "images"} selected</span>
              <span className="text-xs text-fg-3">Tick photos of consecutive pages to read them as one document.</span>
              <span className="ml-auto flex gap-2">
                <Button variant="ghost" size="sm" onClick={() => setPicked([])}>Clear</Button>
                <Button size="sm" disabled={picked.length < 2} onClick={() => setCombining(true)}><Combine /> Combine into one document</Button>
              </span>
            </div>
          )}
          {pages > 1 && (
            <div className="mt-4 flex items-center justify-end gap-2 text-sm text-fg-2">
              <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
              <span className="tabular-nums">Page {page} of {pages}</span>
              <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
            </div>
          )}
        </div>
      </div>

      {renaming && <RenameDialog r={renaming} onClose={() => setRenaming(null)} onDone={refresh} />}
      {moving && <MoveDialog r={moving} folders={folders.data ?? []} onClose={() => setMoving(null)} onDone={refresh} />}
      {deleting && <DeleteDialog r={deleting} onClose={() => setDeleting(null)} onDone={refresh} />}
      {combining && <CombineDialog images={picked} folders={folders.data ?? []} defaultFolder={folder} onClose={() => setCombining(false)}
        onDone={(id) => { setPicked([]); refresh(); nav(`/resources/${id}`); }} />}
      {(newFolder || folderEdit) && <FolderDialog folder={folderEdit} onClose={() => { setNewFolder(false); setFolderEdit(null); }} onDone={refresh}
        onDeleted={(id) => { if (folder === id) setFolder(""); }} />}
    </div>
  );
}

function UploadPanel({ dragging, onPick, statusOf }: { dragging: boolean; onPick: () => void; statusOf: (id: string) => string | undefined }) {
  const jobs = useUploadJobs(); // read here, so progress redraws this panel and not the file list
  const active = jobs.filter((j) => j.state === "uploading" || j.state === "waiting").length;
  const finished = jobs.length - active;
  const qc = useQueryClient();
  // Uploads this browser started that are not in the queue any more: the page was closed or reloaded part-way.
  const unfinished = useQuery({ queryKey: ["unfinished-uploads"], queryFn: () => get<UnfinishedT[]>("/resources/uploads"), enabled: resumableIds().size > 0 });
  const mine = resumableIds();
  const interrupted = active ? [] : (unfinished.data ?? []).filter((u) => mine.has(u.upload_id) && !jobs.some((j) => j.file.name === u.filename && j.file.size === u.size_bytes));
  const discard = useMutation({
    mutationFn: (id: string) => del(`/resources/uploads/${id}`),
    onSuccess: (_, id) => { forgetUpload(id); qc.invalidateQueries({ queryKey: ["unfinished-uploads"] }); qc.invalidateQueries({ queryKey: ["storage"] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Card className={cn("mb-4 border-dashed p-4 transition-colors", dragging && "border-gold bg-gold/5")}>
      <div className="flex flex-wrap items-center gap-3">
        <UploadCloud className="size-5 shrink-0 text-gold" aria-hidden />
        <p className="min-w-0 flex-1 basis-64 text-sm text-fg-2">
          {dragging ? <span className="font-semibold text-gold">Drop to upload</span> : <>Drag files here or <button onClick={onPick} className="font-semibold text-gold hover:underline">choose files</button>. PDF, Word, text, PNG, JPEG or WebP.</>}
        </p>
        {jobs.length > 0 && (
          <span className="text-xs tabular-nums text-fg-3">{active ? `${active} uploading` : "All uploads finished"}</span>
        )}
        {finished > 0 && <Button variant="ghost" size="sm" onClick={clearFinished}>Dismiss finished</Button>}
      </div>
      {jobs.length > 0 && (
        <ul className="mt-3 grid grid-cols-1 gap-2 border-t border-line pt-3" aria-label="Upload queue">
          {jobs.map((j) => <UploadRow key={j.key} j={j} listed={j.resource ? statusOf(j.resource.id) : undefined} />)}
        </ul>
      )}
      {interrupted.length > 0 && (
        <ul className="mt-3 grid grid-cols-1 gap-2 border-t border-line pt-3" aria-label="Interrupted uploads">
          {interrupted.map((u) => (
            <li key={u.upload_id} className="flex min-h-12 items-center gap-3">
              <AlertTriangle className="size-4 shrink-0 text-warning" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-fg">{u.filename}</p>
                <p className="text-xs text-fg-3">Interrupted at {Math.round(u.progress * 100)}% of {formatBytes(u.size_bytes)}. Choose the same file again to continue from there.</p>
              </div>
              <Button variant="secondary" size="sm" onClick={onPick}>Resume</Button>
              <Button variant="ghost" size="icon" aria-label={`Discard ${u.filename}`} disabled={discard.isPending} onClick={() => discard.mutate(u.upload_id)}><X /></Button>
            </li>
          ))}
        </ul>
      )}
      {jobs.length > 0 && <p className="mt-3 text-xs text-fg-3">Uploads continue while you use other pages. If one is interrupted, choose the same file again and it resumes.</p>}
    </Card>
  );
}

const UploadRow = memo(function UploadRow({ j, listed }: { j: UploadJob; listed?: string }) {
  // The file list may be filtered or on another page, so a finished upload follows its own processing status when it is not listed.
  const own = useQuery({
    queryKey: ["upload-status", j.resource?.id], queryFn: () => get<Resource>(`/resources/${j.resource!.id}`), enabled: !!j.resource && !listed, retry: false,
    refetchInterval: (query) => (!query.state.error && PROCESSING.has(query.state.data?.status ?? "queued") ? 4000 : false),
  });
  const status = listed ?? own.data?.status ?? j.resource?.status;
  const pct = Math.round(j.progress * 100);
  const icon = j.state === "done" ? <CheckCircle2 className="size-4 text-success" /> : j.state === "error" ? <AlertTriangle className="size-4 text-danger" />
    : j.state === "waiting" ? <Hourglass className="size-4 text-fg-3" /> : <Loader2 className="size-4 animate-spin text-gold" />;
  let line: React.ReactNode;
  if (j.state === "error") line = <p className="truncate text-xs text-danger" title={j.error}>{j.error}</p>;
  else if (j.state === "done") line = (
    <p className="truncate text-xs text-fg-3">
      {j.duplicate ? "Already in your library, not stored twice" : "Upload completed"}
      {status && <> · <span className={cn(status === "failed" ? "text-danger" : status === "needs_review" ? "text-warning" : status === "completed" ? "text-success" : "text-fg-2")}>{STATUS_LABEL[status] ?? status}</span></>}
    </p>
  );
  else line = <Progress className="mt-1.5" value={pct} tone="gold" label={`Upload ${j.file.name}`} />;
  return (
    <li className="flex h-12 items-center gap-3">
      <span className="grid size-5 shrink-0 place-items-center">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="flex justify-between gap-2 text-sm">
          {j.resource ? <Link to={`/resources/${j.resource.id}`} className="truncate text-fg hover:text-gold">{j.file.name}</Link> : <span className="truncate text-fg">{j.file.name}</span>}
          <span className="w-28 shrink-0 text-right text-xs tabular-nums text-fg-3">
            {j.state === "uploading" ? `${pct}% · ${formatBytes(j.file.size)}` : j.state === "waiting" ? `Waiting · ${formatBytes(j.file.size)}` : formatBytes(j.file.size)}
          </span>
        </div>
        {line}
      </div>
      <div className="flex w-20 shrink-0 justify-end">
        {(j.state === "uploading" || j.state === "waiting") && <Button variant="ghost" size="sm" aria-label={`Cancel ${j.file.name}`} onClick={() => cancel(j.key)}>Cancel</Button>}
        {j.state === "error" && !/Unsupported|Larger than|empty/.test(j.error ?? "") && <Button variant="ghost" size="sm" onClick={() => retry(j.key)}>Retry</Button>}
        {(j.state === "done" || (j.state === "error" && /Unsupported|Larger than|empty/.test(j.error ?? ""))) && (
          <Button variant="ghost" size="icon" aria-label={`Dismiss ${j.file.name}`} onClick={() => dismiss(j.key)}><X /></Button>
        )}
      </div>
    </li>
  );
});

const ResourceRow = memo(function ResourceRow({ r, onRename, onMove, onDelete, onReprocess, picked, onPick }: {
  r: Resource; onRename: (r: Resource) => void; onMove: (r: Resource) => void; onDelete: (r: Resource) => void; onReprocess: (id: string) => void;
  picked?: boolean; onPick?: (r: Resource) => void;
}) {
  const nav = useNavigate();
  const busy = PROCESSING.has(r.status);
  return (
    <li className={cn("flex min-h-16 items-center gap-3 px-4 py-3 hover:bg-surface-2/50", picked && "bg-gold/5")}>
      {onPick ? (
        <input type="checkbox" checked={!!picked} onChange={() => onPick(r)} aria-label={`Select ${r.display_name} to combine`}
          className="size-4 shrink-0 cursor-pointer accent-[var(--gold)]" />
      ) : <span className="size-4 shrink-0" aria-hidden />}
      <KindIcon kind={r.kind} className="size-5 shrink-0" />
      <Link to={`/resources/${r.id}`} className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-fg hover:text-gold">{r.display_name}</p>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-fg-3">
          <span>{KIND_LABEL[r.kind]}</span>
          <span>· {formatBytes(r.size_bytes)}</span>
          {r.page_count ? <span>· {r.page_count} {r.page_count === 1 ? "page" : "pages"}</span> : null}
          <span>· {fmtDateTime(r.created_at)}</span>
          {r.folder_name && <span>· {r.folder_name}</span>}
        </p>
        {(r.status === "failed" || r.status === "needs_review") && (r.status_detail || r.error) && (
          <p className={cn("mt-1 line-clamp-1 text-xs", r.status === "failed" ? "text-danger" : "text-warning")}>{r.status_detail || r.error}</p>
        )}
      </Link>
      <div className="hidden items-center gap-1.5 md:flex">
        {subjectsOf(r).map((s) => <Badge key={s}>{s}</Badge>)}
        {r.scope === "outside_scope" && <Badge tone="warning">Outside CAT scope</Badge>}
        {r.scope === "mixed" && <Badge tone="neutral">Partly outside scope</Badge>}
      </div>
      <Badge tone={statusTone(r.status)} className="min-w-[9.5rem] justify-center">{busy && <Loader2 className="size-3 animate-spin" />}{STATUS_LABEL[r.status] ?? r.status}</Badge>
      <Menu.Root>
        <Menu.Trigger asChild><Button variant="ghost" size="icon" aria-label={`Actions for ${r.display_name}`}><MoreHorizontal /></Button></Menu.Trigger>
        <Menu.Portal>
          <Menu.Content align="end" sideOffset={4} className="z-50 min-w-48 rounded-xl border border-line-strong bg-surface p-1 shadow-xl">
            {[
              { label: r.status === "needs_review" ? "Review extracted text" : "Open details", icon: Eye, on: () => nav(`/resources/${r.id}`) },
              { label: "Preview original", icon: Eye, on: () => openResource(r.id, true), hide: r.kind === "docx" },
              { label: "Download", icon: Download, on: () => openResource(r.id, false) },
              { label: "Rename", icon: Pencil, on: () => onRename(r) },
              { label: "Move to folder", icon: FolderInput, on: () => onMove(r) },
              { label: r.status === "failed" ? "Retry processing" : "Reprocess", icon: RefreshCw, on: () => onReprocess(r.id), hide: busy },
            ].filter((x) => !x.hide).map((x) => (
              <Menu.Item key={x.label} onSelect={x.on} className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm text-fg-2 outline-none data-[highlighted]:bg-surface-2 data-[highlighted]:text-fg">
                <x.icon className="size-4" /> {x.label}
              </Menu.Item>
            ))}
            <Menu.Separator className="my-1 h-px bg-line" />
            <Menu.Item onSelect={() => onDelete(r)} className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm text-danger outline-none data-[highlighted]:bg-surface-2">
              <Trash2 className="size-4" /> Delete
            </Menu.Item>
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
    </li>
  );
});

function RenameDialog({ r, onClose, onDone }: { r: Resource; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(r.display_name);
  const m = useMutation({ mutationFn: () => patch(`/resources/${r.id}`, { display_name: name }), onSuccess: () => { toast.success("Renamed"); onDone(); onClose(); }, onError: (e: Error) => toast.error(e.message) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Rename file" footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={m.isPending} disabled={!name.trim()} onClick={() => m.mutate()}>Save</Button></>}>
      <Field label="Display name">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} autoFocus />}</Field>
    </Dialog>
  );
}

function MoveDialog({ r, folders, onClose, onDone }: { r: Resource; folders: FolderT[]; onClose: () => void; onDone: () => void }) {
  const [target, setTarget] = useState(r.folder_id ?? "root");
  const m = useMutation({
    mutationFn: () => patch(`/resources/${r.id}`, target === "root" ? { move_to_root: true } : { folder_id: target }),
    onSuccess: () => { toast.success("Moved"); onDone(); onClose(); }, onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Move "${r.display_name}"`} footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={m.isPending} onClick={() => m.mutate()}>Move</Button></>}>
      <Field label="Folder">{(p) => <Select {...p} value={target} onChange={(e) => setTarget(e.target.value)}><option value="root">No folder (All files)</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select>}</Field>
    </Dialog>
  );
}

function CombineDialog({ images, folders, defaultFolder, onClose, onDone }: {
  images: Resource[]; folders: FolderT[]; defaultFolder: string; onClose: () => void; onDone: (id: string) => void;
}) {
  const [order, setOrder] = useState(images);
  const [name, setName] = useState("");
  const [target, setTarget] = useState(defaultFolder || images[0]?.folder_id || "");
  const [removeOriginals, setRemoveOriginals] = useState(false);
  const move = (i: number, d: -1 | 1) => setOrder((o) => { const n = [...o]; [n[i], n[i + d]] = [n[i + d], n[i]]; return n; });
  const m = useMutation({
    mutationFn: () => post<Resource>("/resources/combine", { resource_ids: order.map((r) => r.id), name: name.trim(), folder_id: target || null, remove_originals: removeOriginals }),
    onSuccess: (res) => { toast.success(`Combined ${order.length} images. Reading them now.`); onDone(res.id); onClose(); },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Combine images into one document"
      description="Each image becomes one page, in this order. The document is read like a scanned PDF, and practice questions cite its page numbers."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={m.isPending} disabled={!name.trim()} onClick={() => m.mutate()}><Combine /> Combine {order.length} pages</Button></>}>
      <div className="grid gap-4">
        <Field label="Document name">{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Ratio and proportion notes" autoFocus maxLength={200} />}</Field>
        <div>
          <p className="mb-1.5 text-sm font-medium text-fg">Page order</p>
          <ol className="max-h-64 divide-y divide-line overflow-y-auto rounded-xl border border-line scrollbar-thin">
            {order.map((r, i) => (
              <li key={r.id} className="flex items-center gap-2 px-3 py-2 text-sm">
                <span className="w-14 shrink-0 tabular-nums text-fg-3">Page {i + 1}</span>
                <span className="min-w-0 flex-1 truncate text-fg">{r.display_name}</span>
                <Button variant="ghost" size="icon" aria-label={`Move ${r.display_name} up`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp /></Button>
                <Button variant="ghost" size="icon" aria-label={`Move ${r.display_name} down`} disabled={i === order.length - 1} onClick={() => move(i, 1)}><ArrowDown /></Button>
              </li>
            ))}
          </ol>
        </div>
        <Field label="Folder">{(p) => <Select {...p} value={target} onChange={(e) => setTarget(e.target.value)}><option value="">No folder (All files)</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select>}</Field>
        <label className="flex items-start gap-2 text-sm text-fg-2">
          <input type="checkbox" checked={removeOriginals} onChange={(e) => setRemoveOriginals(e.target.checked)} className="mt-0.5 size-4" />
          <span>Delete the {order.length} separate images after combining (frees their storage; this cannot be undone)</span>
        </label>
      </div>
    </Dialog>
  );
}

function DeleteDialog({ r, onClose, onDone }: { r: Resource; onClose: () => void; onDone: () => void }) {
  const m = useMutation({ mutationFn: () => del(`/resources/${r.id}`), onSuccess: () => { toast.success("File deleted"); onDone(); onClose(); }, onError: (e: Error) => toast.error(e.message) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Delete this file?" description={<>"{r.display_name}" will be permanently removed with its extracted text and search index. Practice sessions already generated from it are kept. This cannot be undone.</>}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="danger" loading={m.isPending} onClick={() => m.mutate()}><Trash2 /> Delete permanently</Button></>} />
  );
}

function FolderDialog({ folder, onClose, onDone, onDeleted }: { folder: FolderT | null; onClose: () => void; onDone: () => void; onDeleted: (id: string) => void }) {
  const [name, setName] = useState(folder?.name ?? "");
  const save = useMutation({
    mutationFn: () => (folder ? patch(`/resources/folders/${folder.id}`, { name }) : post("/resources/folders", { name })),
    onSuccess: () => { toast.success(folder ? "Folder renamed" : "Folder created"); onDone(); onClose(); }, onError: (e: Error) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => del(`/resources/folders/${folder!.id}`),
    onSuccess: () => { toast.success("Folder deleted. Its files are still in All files."); onDeleted(folder!.id); onDone(); onClose(); },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={folder ? "Edit folder" : "New folder"}
      footer={<>
        {folder && <Button variant="ghost" className="mr-auto text-danger" loading={remove.isPending} onClick={() => remove.mutate()}><Trash2 /> Delete folder</Button>}
        <Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={save.isPending} disabled={!name.trim()} onClick={() => save.mutate()}>Save</Button>
      </>}>
      <Field label="Folder name" hint={folder ? "Deleting a folder keeps its files; they stay in All files." : undefined}>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} autoFocus />}</Field>
    </Dialog>
  );
}
