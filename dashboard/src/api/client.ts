import type {
  Article,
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
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  token: string | null,
  init: RequestInit = {}
): Promise<T> {
  const headers = new Headers(init.headers ?? {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const payload = (await resp.json()) as { detail?: string };
      if (payload.detail) detail = payload.detail;
    } catch {
      // keep statusText
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export const apiClient = {
  login: (username: string, password: string) =>
    request<TokenResponse>("/auth/login", null, {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),

  me: (token: string) => request<UserProfile>("/auth/me", token),

  listDocuments: (token: string, status?: string) =>
    request<DocumentSummary[]>(
      `/documents${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      token
    ),

  getDocument: (token: string, documentId: string) =>
    request<DocumentDetail>(`/documents/${documentId}`, token),

  fetchDocumentImageBlobUrl: async (
    token: string,
    documentId: string,
    kind: "original" | "preprocessed"
  ): Promise<string> => {
    const resp = await fetch(`${API_BASE}/documents/${documentId}/image/${kind}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) {
      throw new ApiError(resp.status, "Image unavailable");
    }
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  },

  rejectDocument: (
    token: string,
    documentId: string,
    returnForCorrection: boolean,
    comment: string
  ) =>
    request(`/documents/${documentId}/reject`, token, {
      method: "POST",
      body: JSON.stringify({ return_for_correction: returnForCorrection, comment }),
    }),

  reprocessDocument: (token: string, documentId: string) =>
    request<DocumentDetail>(`/documents/${documentId}/reprocess`, token, { method: "POST" }),

  listBatches: (token: string) => request<Batch[]>("/batches", token),

  getBatchDetail: (token: string, batchId: string) =>
    request<BatchDetail>(`/batches/${batchId}`, token),

  approveBatch: (token: string, batchId: string, comment?: string) =>
    request<BatchDetail>(`/batches/${batchId}/approve`, token, {
      method: "POST",
      body: JSON.stringify({ comment: comment || null }),
    }),

  getSageSession: (token: string) => request<SageSessionStatus>("/sage/session", token),

  prepareSageBatch: (token: string, batchId: string) =>
    request(`/sage/batches/${batchId}/prepare`, token, { method: "POST" }),

  retrySageDocument: (token: string, documentId: string) =>
    request<SageMovement>(`/sage/documents/${documentId}/retry`, token, { method: "POST" }),

  markDocumentRegistered: (
    token: string,
    documentId: string,
    sageDocRef?: string,
    comment?: string
  ) =>
    request<DocumentSummary>(`/sage/documents/${documentId}/mark-registered`, token, {
      method: "POST",
      body: JSON.stringify({ sage_doc_ref: sageDocRef || null, comment: comment || null }),
    }),

  listSageMovements: (token: string, batchId?: string) =>
    request<SageMovement[]>(
      `/sage/movements${batchId ? `?batch_id=${encodeURIComponent(batchId)}` : ""}`,
      token
    ),

  getSageBatchReport: (token: string, batchId: string) =>
    request<SageBatchReport>(`/sage/batches/${batchId}/report`, token),

  searchArticles: (token: string, q: string) =>
    request<Article[]>(`/catalogue/articles?q=${encodeURIComponent(q)}&limit=50`, token),

  listSections: (token: string) => request<Section[]>("/catalogue/sections", token),

  importCatalogue: (token: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<CatalogueImportSummary>("/catalogue/import", token, {
      method: "POST",
      body: form,
    });
  },
};
