import { afterEach, expect, it, vi } from "vitest";

let n = 0;
const gates: (() => void)[] = [];
vi.mock("@/lib/api", () => ({
  get: vi.fn(),
  del: vi.fn(async () => undefined),
  post: vi.fn(async (url: string) => (url.endsWith("/complete") ? { id: "r" } : { upload_id: `u${++n}`, chunk_size: 100, total_parts: 1, received_parts: [] })),
  api: vi.fn(() => new Promise<void>((r) => gates.push(r))),
}));
import { forgetUpload, resumableIds, uploadFile } from "@/lib/upload";

afterEach(() => localStorage.clear());

it("keeps a resume record for every file uploading at the same time", async () => {
  const f = (name: string) => new File(["x"], name, { lastModified: 1 });
  const a = uploadFile(f("a.pdf"), null, () => undefined);
  uploadFile(f("b.pdf"), null, () => undefined);
  await new Promise((r) => setTimeout(r, 0));
  expect([...resumableIds()].sort()).toEqual(["u1", "u2"]);
  gates[0]();
  await a.promise;
  expect([...resumableIds()]).toEqual(["u2"]);
  forgetUpload("u2");
  expect(resumableIds().size).toBe(0);
});
