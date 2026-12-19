import type { CurriculumKey } from "../types/contracts";
export type Account = {
  id: string;
  username: string;
  display_name: string;
  curriculum_id: string;
};
export type Evidence = { file: string; page: number; excerpt?: string };
export type CurriculumOption = {
  key: CurriculumKey;
  name: string;
  track: string | null;
  source: Evidence;
  coverage: string;
};
export type CourseOption = {
  code: string;
  name: string;
  credits: number | null;
  category: string;
  group?: string;
  evidence?: Evidence;
};
export type ModuleProgress = {
  name: string;
  category: string;
  required: number | null;
  earned: number;
  in_progress: number;
  remaining: number | null;
  status: string;
  nested: boolean;
  mapped_courses: number;
  evidence: Evidence | null;
  course_codes: string[];
};
export type Progress = {
  curriculum: CurriculumKey;
  state_version: number;
  completeness: string;
  course_required: number | null;
  earned: number;
  in_progress: number;
  remaining: number | null;
  practice_required: number | null;
  graduation_required: number | null;
  modules: ModuleProgress[];
  summary: string;
  notes: string[];
};
export type DraftRow = {
  name: string;
  code: string;
  recognized_code?: string;
  status: "PASSED" | "FAILED" | "IN_PROGRESS" | "UNKNOWN";
  grade: number | null;
  options: string[];
  selected: boolean;
  warning?: string;
};
export type ImportDraft = {
  curriculum: CurriculumKey;
  state_version: number;
  document_type: string;
  rows: DraftRow[];
  notice: string;
};
const base = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");
export async function studentRequest<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const ctrl = new AbortController(),
    timer = window.setTimeout(() => ctrl.abort(), 110000);
  try {
    const image = body instanceof File;
    const r = await fetch(base + "/student" + path, {
      method,
      credentials: "same-origin",
      signal: ctrl.signal,
      headers: {
        "X-PathPilot-Request": "student-app",
        ...(!["/login", "/register", "/me"].includes(path)
          ? {
              "X-PathPilot-Account-Scope":
                sessionStorage.getItem("pathpilot-account-scope") || "",
            }
          : {}),
        ...(body
          ? { "Content-Type": image ? (body as File).type : "application/json" }
          : {}),
      },
      body: body ? (image ? (body as File) : JSON.stringify(body)) : undefined,
    });
    const data = await r.json().catch(() => null);
    if (!r.ok) {
      if (r.status === 401 && !["/login", "/me"].includes(path))
        window.dispatchEvent(new Event("pathpilot-session-expired"));
      throw new Error(
        typeof data?.detail === "string"
          ? data.detail
          : r.status === 422
            ? "请检查输入内容是否完整、格式是否正确。"
            : "服务暂时不可用，请稍后重试。",
      );
    }
    return data as T;
  } catch (e) {
    if (e instanceof Error && e.name === "AbortError")
      throw new Error("请求超时，请重试。");
    throw e;
  } finally {
    window.clearTimeout(timer);
  }
}
export function sourceUrl(e: Evidence) {
  return (
    base +
    "/student/source?file=" +
    encodeURIComponent(e.file) +
    "#page=" +
    e.page
  );
}
