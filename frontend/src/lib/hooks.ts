import { useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { get } from "./api";
import type { Subject, TaxonomyTree } from "./types";

export function useTaxonomy() {
  return useQuery({ queryKey: ["taxonomy"], queryFn: () => get<TaxonomyTree>("/taxonomy"), staleTime: Infinity });
}

export function useChapters(subject: Subject | "" | null | undefined) {
  const { data } = useTaxonomy();
  return data?.subjects.find((s) => s.code === subject)?.chapters ?? [];
}

export function usePublicConfig() {
  return useQuery({
    queryKey: ["public-config"],
    queryFn: () => get<{ support_email: string | null; llm_enabled: boolean; max_upload_mb: number; quota_gb: number }>("/config/public"),
    staleTime: Infinity,
  });
}

export function useTopicLabel() {
  const { data } = useTaxonomy();
  return (code: string | null | undefined) => {
    if (!code || !data) return code ?? "";
    for (const s of data.subjects) for (const c of s.chapters) for (const t of c.subtopics) if (t.code === code) return `${c.name} › ${t.name}`;
    return code;
  };
}

const reducedQuery = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null);
function subscribeReduced(cb: () => void) {
  const mq = reducedQuery();
  mq?.addEventListener?.("change", cb);
  const mo = new MutationObserver(cb); // the app's own Reduce motion setting is a class on <html>
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => { mq?.removeEventListener?.("change", cb); mo.disconnect(); };
}
/** True when the system or the app's own setting asks for less motion. Needed for SVG animation, which CSS rules do not stop. */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribeReduced, () => !!reducedQuery()?.matches || document.documentElement.classList.contains("reduce-motion"), () => false);
}
