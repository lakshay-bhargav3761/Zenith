import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";

const pending: { resolve: (r: unknown) => void; reject: (e: Error) => void; file: File }[] = [];
vi.mock("@/lib/upload", () => ({
  uploadFile: (file: File) => {
    let resolve!: (r: unknown) => void, reject!: (e: Error) => void;
    const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
    pending.push({ resolve, reject, file });
    return { promise, cancel: () => reject(Object.assign(new Error("cancelled"), { name: "AbortError" })) };
  },
}));

import { clearUploads, addFiles, clearFinished, onUploaded, retry, useUploadJobs } from "@/lib/uploadQueue";

const file = (name: string, size = 10) => new File([new Uint8Array(size)], name, { lastModified: 1 });
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

afterEach(() => { clearUploads(); pending.length = 0; });

describe("upload queue", () => {
  it("keeps finished uploads listed until dismissed and reports each completion", async () => {
    const done = vi.fn();
    const off = onUploaded(done);
    const { result } = renderHook(() => useUploadJobs());
    act(() => { addFiles([file("a.pdf"), file("b.png")], null); });
    expect(result.current.map((j) => j.state)).toEqual(["uploading", "uploading"]);
    pending[0].resolve({ id: "r1", kind: "pdf", status: "queued" });
    await flush();
    expect(result.current.find((j) => j.file.name === "a.pdf")?.state).toBe("done");
    expect(done).toHaveBeenCalledTimes(1);
    expect(result.current).toHaveLength(2);
    act(() => clearFinished());
    expect(result.current.map((j) => j.file.name)).toEqual(["b.png"]);
    off();
  });

  it("ignores the same file dropped twice while it is still uploading", () => {
    const first = addFiles([file("notes.jpg")], null);
    const again = addFiles([file("notes.jpg")], null);
    expect(first.added).toBe(1);
    expect(again).toEqual({ added: 0, skipped: ["notes.jpg"] });
    expect(pending).toHaveLength(1);
  });

  it("rejects unsupported and oversized files without uploading, and retries failures", async () => {
    const { result } = renderHook(() => useUploadJobs());
    act(() => { addFiles([file("virus.exe"), file("huge.pdf", 50), file("ok.txt")], null, 20); });
    expect(pending).toHaveLength(1);
    const byName = (n: string) => result.current.find((j) => j.file.name === n)!;
    expect(byName("virus.exe").error).toMatch(/Unsupported/);
    expect(byName("huge.pdf").error).toMatch(/per-file limit/);
    pending[0].reject(new Error("Network error"));
    await flush();
    expect(byName("ok.txt").state).toBe("error");
    act(() => retry(byName("ok.txt").key));
    expect(byName("ok.txt").state).toBe("uploading");
    expect(pending).toHaveLength(2);
  });

  it("runs at most three uploads at a time", async () => {
    act(() => { addFiles(["1", "2", "3", "4", "5"].map((n) => file(`${n}.pdf`)), null); });
    expect(pending).toHaveLength(3);
    pending[0].resolve({ id: "x", kind: "pdf", status: "queued" });
    await flush();
    expect(pending).toHaveLength(4);
  });
});
