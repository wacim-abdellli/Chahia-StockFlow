import type {
  Article,
  AuditLogEntry,
  Batch,
  BatchDetail,
  CatalogueImportSummary,
  DocumentDetail,
  DocumentSummary,
  SageBatchReport,
  SageMovement,
  SageSessionStatus,
  Section,
  TokenResponse,
  UserProfile,
  UserRole,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(fn: (() => void) | null) {
  unauthorizedHandler = fn;
}

function parseErrorDetail(detail: unknown, fallback: string): string {
  if (!detail) return fallback;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          return String((item as { msg: unknown }).msg);
        }
        return JSON.stringify(item);
      })
      .join(" • ");
  }
  return JSON.stringify(detail);
}

async function request<T>(
  path: string,
  token: string | null,
  init: RequestInit = {},
  timeoutMs = 30_000
): Promise<T> {
  const headers = new Headers(init.headers ?? {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const controller = new AbortController();
  const externalSignal = init.signal;
  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort();
    else externalSignal.addEventListener("abort", onExternalAbort, { once: true });
  }
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const resp = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
    });
    if (!resp.ok) {
      let detail = resp.statusText || `Erreur HTTP ${resp.status}`;
      try {
        const payload = (await resp.json()) as { detail?: unknown };
        detail = parseErrorDetail(payload.detail, detail);
      } catch {
        // keep statusText
      }
      if (resp.status === 401 && path !== "/auth/login") {
        unauthorizedHandler?.();
      }
      throw new ApiError(resp.status, detail);
    }
    if (resp.status === 204) {
      return undefined as T;
    }
    const text = await resp.text();
    if (!text) return undefined as T;
    return JSON.parse(text) as T;
  } finally {
    window.clearTimeout(timer);
    externalSignal?.removeEventListener("abort", onExternalAbort);
  }
}

async function requestWithTotal<T>(
  path: string,
  token: string | null,
  init: RequestInit = {}
): Promise<{ items: T[]; total: number }> {
  const headers = new Headers(init.headers ?? {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    let detail = resp.statusText || `Erreur HTTP ${resp.status}`;
    try {
      const payload = (await resp.json()) as { detail?: unknown };
      detail = parseErrorDetail(payload.detail, detail);
    } catch {
      // ignore
    }
    if (resp.status === 401) unauthorizedHandler?.();
    throw new ApiError(resp.status, detail);
  }
  const items = (await resp.json()) as T[];
  const rawTotal = resp.headers.get("X-Total-Count");
  const total = rawTotal ? Number.parseInt(rawTotal, 10) : items.length;
  return { items, total: Number.isNaN(total) ? items.length : total };
}

export const apiClient = {
  login: (username: string, password: string) =>
    request<TokenResponse>("/auth/login", null, {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),

  logout: (token: string) =>
    request<{ status: string }>("/auth/logout", token, { method: "POST" }).catch(() => ({
      status: "logged_out",
    })),

  me: (token: string) => request<UserProfile>("/auth/me", token),

  listDocuments: (
    token: string,
    opts?: { status?: string; search?: string; sectionId?: number | null; limit?: number; offset?: number }
  ) => {
    const params = new URLSearchParams();
    params.set("limit", String(opts?.limit ?? 200));
    if (opts?.offset) params.set("offset", String(opts.offset));
    if (opts?.status) params.set("status", opts.status);
    if (opts?.search) params.set("search", opts.search);
    if (opts?.sectionId != null) params.set("section_id", String(opts.sectionId));
    return requestWithTotal<DocumentSummary>(`/documents?${params.toString()}`, token);
  },

  getDocument: (token: string, documentId: string, signal?: AbortSignal) =>
    request<DocumentDetail>(`/documents/${encodeURIComponent(documentId)}`, token, { signal }),

  fetchDocumentImageBlobUrl: async (
    token: string,
    documentId: string,
    kind: "original" | "preprocessed",
    signal?: AbortSignal
  ): Promise<string> => {
    const resp = await fetch(
      `${API_BASE}/documents/${encodeURIComponent(documentId)}/image/${encodeURIComponent(kind)}`,
      {
        headers: { Authorization: `Bearer ${token}` },
        signal,
      }
    );
    if (!resp.ok) {
      if (resp.status === 401) unauthorizedHandler?.();
      throw new ApiError(resp.status, "Image indisponible");
    }
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  },

  updateDocumentHeader: (
    token: string,
    documentId: string,
    payload: {
      paper_bon_number?: string | null;
      section_id?: number | null;
      bon_date?: string | null;
      has_signature?: boolean | null;
      reason?: string;
    }
  ) =>
    request<DocumentDetail>(`/documents/${encodeURIComponent(documentId)}`, token, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  addDocumentLine: (
    token: string,
    documentId: string,
    payload: { article_code: string; quantity: string; unit?: string | null; lot_number?: string | null }
  ) =>
    request<DocumentDetail>(`/documents/${encodeURIComponent(documentId)}/lines`, token, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateDocumentLine: (
    token: string,
    documentId: string,
    lineId: string,
    payload: {
      article_code?: string | null;
      quantity?: string | null;
      unit?: string | null;
      lot_number?: string | null;
      reason?: string;
    }
  ) =>
    request<DocumentDetail>(
      `/documents/${encodeURIComponent(documentId)}/lines/${encodeURIComponent(lineId)}`,
      token,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    ),

  deleteDocumentLine: (token: string, documentId: string, lineId: string) =>
    request<DocumentDetail>(
      `/documents/${encodeURIComponent(documentId)}/lines/${encodeURIComponent(lineId)}`,
      token,
      { method: "DELETE" }
    ),

  confirmDocument: (token: string, documentId: string) =>
    request<DocumentDetail>(`/documents/${encodeURIComponent(documentId)}/confirm`, token, {
      method: "POST",
    }),

  deleteDocument: (token: string, documentId: string) =>
    request<{ status: string }>(`/documents/${encodeURIComponent(documentId)}`, token, {
      method: "DELETE",
    }),

  rejectDocument: (
    token: string,
    documentId: string,
    returnForCorrection: boolean,
    comment: string
  ) =>
    request(`/documents/${encodeURIComponent(documentId)}/reject`, token, {
      method: "POST",
      body: JSON.stringify({ return_for_correction: returnForCorrection, comment }),
    }),

  reprocessDocument: (token: string, documentId: string) =>
    request<DocumentDetail>(
      `/documents/${encodeURIComponent(documentId)}/reprocess`,
      token,
      { method: "POST" },
      120_000
    ),

  listBatches: (token: string, limit = 100) =>
    requestWithTotal<Batch>(`/batches?limit=${limit}`, token),

  createBatch: (token: string, title: string, targetCount: number) =>
    request<Batch>("/batches", token, {
      method: "POST",
      body: JSON.stringify({ title, target_count: targetCount }),
    }),

  getBatchDetail: (token: string, batchId: string, signal?: AbortSignal) =>
    request<BatchDetail>(`/batches/${encodeURIComponent(batchId)}`, token, { signal }),

  addDocumentToBatch: (token: string, batchId: string, documentId: string) =>
    request<BatchDetail>(`/batches/${encodeURIComponent(batchId)}/documents`, token, {
      method: "POST",
      body: JSON.stringify({ document_id: documentId }),
    }),

  removeDocumentFromBatch: (token: string, batchId: string, documentId: string) =>
    request<BatchDetail>(
      `/batches/${encodeURIComponent(batchId)}/documents/${encodeURIComponent(documentId)}`,
      token,
      { method: "DELETE" }
    ),

  submitBatch: (token: string, batchId: string) =>
    request<BatchDetail>(`/batches/${encodeURIComponent(batchId)}/submit`, token, {
      method: "POST",
    }),

  approveBatch: (token: string, batchId: string, comment?: string) =>
    request<BatchDetail>(`/batches/${encodeURIComponent(batchId)}/approve`, token, {
      method: "POST",
      body: JSON.stringify({ comment: comment || null }),
    }),

  getSageSession: (token: string) => request<SageSessionStatus>("/sage/session", token),

  prepareSageBatch: (token: string, batchId: string) =>
    request(
      `/sage/batches/${encodeURIComponent(batchId)}/prepare`,
      token,
      { method: "POST" },
      600_000
    ),

  retrySageDocument: (token: string, documentId: string) =>
    request<SageMovement>(
      `/sage/documents/${encodeURIComponent(documentId)}/retry`,
      token,
      { method: "POST" },
      120_000
    ),

  markDocumentRegistered: (
    token: string,
    documentId: string,
    sageDocRef?: string,
    comment?: string
  ) =>
    request<DocumentSummary>(
      `/sage/documents/${encodeURIComponent(documentId)}/mark-registered`,
      token,
      {
        method: "POST",
        body: JSON.stringify({ sage_doc_ref: sageDocRef || null, comment: comment || null }),
      }
    ),

  listSageMovements: (token: string, batchId?: string) =>
    request<SageMovement[]>(
      `/sage/movements${batchId ? `?batch_id=${encodeURIComponent(batchId)}` : ""}`,
      token
    ),

  getSageBatchReport: (token: string, batchId: string, signal?: AbortSignal) =>
    request<SageBatchReport>(`/sage/batches/${encodeURIComponent(batchId)}/report`, token, {
      signal,
    }),

  searchArticles: (token: string, q: string, includeInactive = false, limit = 50, signal?: AbortSignal) =>
    request<Article[]>(
      `/catalogue/articles?q=${encodeURIComponent(q)}&limit=${limit}&include_inactive=${includeInactive}`,
      token,
      { signal }
    ),

  createArticle: (
    token: string,
    payload: { code: string; designation: string; unit: string; movement_family?: string | null }
  ) =>
    request<Article>("/catalogue/articles", token, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateArticle: (
    token: string,
    articleId: string,
    payload: { designation?: string; unit?: string; movement_family?: string | null; is_active?: boolean }
  ) =>
    request<Article>(`/catalogue/articles/${encodeURIComponent(articleId)}`, token, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listSections: (token: string, includeInactive = false) =>
    request<Section[]>(`/catalogue/sections?include_inactive=${includeInactive}`, token),

  createSection: (
    token: string,
    payload: { code: string; name: string; sage_section_code?: string | null }
  ) =>
    request<Section>("/catalogue/sections", token, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateSection: (
    token: string,
    sectionId: number,
    payload: { name?: string; sage_section_code?: string | null; is_active?: boolean }
  ) =>
    request<Section>(`/catalogue/sections/${sectionId}`, token, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  importCatalogue: (token: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<CatalogueImportSummary>("/catalogue/import", token, {
      method: "POST",
      body: form,
    });
  },

  listUsers: (token: string) => request<UserProfile[]>("/users", token),

  createUser: (
    token: string,
    payload: { username: string; full_name: string; password: string; role: UserRole }
  ) =>
    request<UserProfile>("/users", token, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateUser: (
    token: string,
    userId: string,
    payload: { full_name?: string; role?: UserRole; is_active?: boolean; password?: string }
  ) =>
    request<UserProfile>(`/users/${encodeURIComponent(userId)}`, token, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listAuditLogs: (token: string, action?: string, limit = 100) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (action) params.set("action", action);
    return request<AuditLogEntry[]>(`/audit-logs?${params.toString()}`, token);
  },
};
