import { useEffect } from "react";
import { useQueries, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { get } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { syncLibrary } from "@/lib/sync";
import type { Resource } from "@/lib/types";
import { useUploadJobs } from "@/lib/uploadQueue";
import { PROCESSING } from "@/lib/utils";

const told = new Set<string>(); // files whose result was already handled, so nothing is announced twice

/** Follows files uploaded in this visit until they are read, whichever page is open. Asks nothing when there are none. */
export function ProcessingNotices() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const ids = [...new Set(useUploadJobs().flatMap((j) => (j.state === "done" && j.resource && !j.duplicate ? [j.resource.id] : [])))].filter((id) => !told.has(id));
  const results = useQueries({
    queries: ids.map((id) => ({
      queryKey: ["upload-status", id], queryFn: () => get<Resource>(`/resources/${id}`), retry: false,
      refetchInterval: (q: { state: { error: unknown; data?: Resource } }) => (!q.state.error && PROCESSING.has(q.state.data?.status ?? "queued") ? 4000 : false) as number | false,
    })),
  });
  const finished = results.flatMap((r) => (r.data && !PROCESSING.has(r.data.status) ? [r.data] : []));
  const key = finished.map((r) => r.id).join();
  const show = me?.preferences.processing_notifications !== false;
  useEffect(() => {
    for (const r of finished) {
      if (told.has(r.id)) continue;
      told.add(r.id);
      void syncLibrary(qc);
      if (!show) continue;
      if (r.status === "completed") toast.success(`${r.display_name} is ready to practise from`);
      else if (r.status === "needs_review") toast.warning(`${r.display_name} was read, but some pages need your review`);
      else toast.error(`${r.display_name} could not be processed. Open it to see why.`);
    }
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
