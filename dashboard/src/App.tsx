import { useCallback, useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Bot,
  FileCheck2,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  RefreshCw,
  Shield,
  X,
} from "lucide-react";
import { apiClient } from "./api/client";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { AdminPage } from "./pages/AdminPage";
import { BatchesPage } from "./pages/BatchesPage";
import { CataloguePage } from "./pages/CataloguePage";
import { DocumentReviewPage } from "./pages/DocumentReviewPage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SageConsolePage } from "./pages/SageConsolePage";
import type { Batch, DocumentSummary, Section } from "./types/api";

type TabKey = "overview" | "batches" | "review" | "sage" | "catalogue" | "admin";

interface ToastItem {
  id: number;
  kind: "success" | "error" | "info";
  msg: string;
}

function readHashRoute(): { tab: TabKey; id: string | null } {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [seg, id] = raw.split("/");
  const valid: TabKey[] = ["overview", "batches", "review", "sage", "catalogue", "admin"];
  const tab = valid.includes(seg as TabKey) ? (seg as TabKey) : "overview";
  return { tab, id: id || null };
}

function DashboardShell() {
  const { token, user, loading, logout } = useAuth();
  const initialRoute = readHashRoute();
  const [tab, setTab] = useState<TabKey>(initialRoute.tab);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [totalDocuments, setTotalDocuments] = useState(0);
  const [sections, setSections] = useState<Section[]>([]);
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(
    initialRoute.tab === "batches" ? initialRoute.id : null
  );
  const [selectedDocId, setSelectedDocId] = useState<string | null>(
    initialRoute.tab === "review" ? initialRoute.id : null
  );
  const [reviewStatusFilter, setReviewStatusFilter] = useState("");

  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const toastSeq = useRef(1);

  const pushToast = useCallback((kind: "success" | "error" | "info", msg: string) => {
    const id = toastSeq.current++;
    setToasts((prev) => [...prev, { id, kind, msg }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const refreshAll = useCallback(async () => {
    if (!token) return;
    setRefreshing(true);
    setFetchError(null);
    try {
      const [bRes, dRes, s] = await Promise.all([
        apiClient.listBatches(token),
        apiClient.listDocuments(token, { limit: 200 }),
        apiClient.listSections(token),
      ]);
      setBatches(bRes.items);
      setDocuments(dRes.items);
      setTotalDocuments(dRes.total);
      setSections(s);
      setLastUpdated(new Date());
    } catch (e) {
      setFetchError(e instanceof Error ? e.message : "Erreur de synchronisation");
    } finally {
      setRefreshing(false);
    }
  }, [token]);

  useEffect(() => {
    if (!token) {
      // Clear cached data cleanly on logout so next user sees nothing stale
      setBatches([]);
      setDocuments([]);
      setTotalDocuments(0);
      setSections([]);
      setSelectedBatchId(null);
      setSelectedDocId(null);
      setFetchError(null);
      return;
    }
    void refreshAll();
  }, [token, refreshAll]);

  useEffect(() => {
    if (!token || !autoRefresh) return;
    const timer = window.setInterval(() => {
      void refreshAll();
    }, 30_000);
    return () => window.clearInterval(timer);
  }, [token, autoRefresh, refreshAll]);

  // Sync URL hash for Back/Forward & reload resilience
  useEffect(() => {
    if (!token) return;
    const id =
      tab === "batches" ? selectedBatchId : tab === "review" ? selectedDocId : null;
    const nextHash = id ? `#/${tab}/${id}` : `#/${tab}`;
    if (window.location.hash !== nextHash) {
      window.location.hash = nextHash;
    }
  }, [token, tab, selectedBatchId, selectedDocId]);

  useEffect(() => {
    const onHashChange = () => {
      const parsed = readHashRoute();
      setTab(parsed.tab);
      if (parsed.tab === "batches" && parsed.id) setSelectedBatchId(parsed.id);
      if (parsed.tab === "review" && parsed.id) setSelectedDocId(parsed.id);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  if (loading) {
    return (
      <div className="login-wrap">
        <div className="card login-card" style={{ textAlign: "center" }}>
          Chargement de votre session…
        </div>
      </div>
    );
  }
  if (!token || !user) {
    return <LoginPage />;
  }

  const pendingBatchesCount = batches.filter((b) => b.status === "in_review").length;
  const attentionDocsCount = documents.filter(
    (d) => d.status === "needs_correction" || d.status === "failed"
  ).length;
  const sageActionCount = documents.filter(
    (d) => d.status === "prepared_in_sage" || d.status === "failed"
  ).length;

  const navigate = (next: TabKey) => {
    setTab(next);
    setDrawerOpen(false);
  };

  return (
    <div className="layout">
      <div className="mobile-bar">
        <strong>Chahia StockFlow</strong>
        <button
          className="btn btn-sm"
          style={{ background: "transparent", color: "#fff", borderColor: "rgba(255,255,255,0.25)" }}
          onClick={() => setDrawerOpen((v) => !v)}
          aria-label="Menu"
        >
          {drawerOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
      </div>

      <aside className={`sidebar ${drawerOpen ? "open" : ""}`}>
        <div className="brand">
          <h1>Chahia StockFlow</h1>
          <span>Les Abattoirs Chahia</span>
        </div>

        <button
          className={`nav-btn ${tab === "overview" ? "active" : ""}`}
          aria-current={tab === "overview" ? "page" : undefined}
          onClick={() => navigate("overview")}
        >
          <LayoutDashboard size={17} />
          <span>Vue générale</span>
        </button>
        <button
          className={`nav-btn ${tab === "batches" ? "active" : ""}`}
          aria-current={tab === "batches" ? "page" : undefined}
          onClick={() => navigate("batches")}
        >
          <Layers size={17} />
          <span>Lots (Batches)</span>
          {pendingBatchesCount > 0 && <span className="nav-badge">{pendingBatchesCount}</span>}
        </button>
        <button
          className={`nav-btn ${tab === "review" ? "active" : ""}`}
          aria-current={tab === "review" ? "page" : undefined}
          onClick={() => navigate("review")}
        >
          <FileCheck2 size={17} />
          <span>Contrôle Bons</span>
          {attentionDocsCount > 0 && <span className="nav-badge">{attentionDocsCount}</span>}
        </button>
        <button
          className={`nav-btn ${tab === "sage" ? "active" : ""}`}
          aria-current={tab === "sage" ? "page" : undefined}
          onClick={() => navigate("sage")}
        >
          <Bot size={17} />
          <span>Préparation Sage X3</span>
          {sageActionCount > 0 && <span className="nav-badge">{sageActionCount}</span>}
        </button>
        <button
          className={`nav-btn ${tab === "catalogue" ? "active" : ""}`}
          aria-current={tab === "catalogue" ? "page" : undefined}
          onClick={() => navigate("catalogue")}
        >
          <BookOpen size={17} />
          <span>Catalogue &amp; Sections</span>
        </button>
        <button
          className={`nav-btn ${tab === "admin" ? "active" : ""}`}
          aria-current={tab === "admin" ? "page" : undefined}
          onClick={() => navigate("admin")}
        >
          <Shield size={17} />
          <span>Comptes &amp; Audit</span>
        </button>

        <div style={{ marginTop: "auto", paddingTop: 16, borderTop: "1px solid rgba(255,255,255,0.12)" }}>
          <div style={{ fontSize: "0.85rem", marginBottom: 10, paddingInline: 6 }}>
            <strong>{user.full_name}</strong>
            <div style={{ color: "#94a3b8", fontSize: "0.76rem" }}>Rôle : {user.role_name}</div>
          </div>
          <button className="nav-btn" style={{ width: "100%" }} onClick={logout}>
            <LogOut size={16} /> Déconnexion
          </button>
        </div>
      </aside>

      <main className="main">
        <div className="topbar">
          <div>
            <h2 style={{ margin: 0 }}>
              {tab === "overview" && "Tableau de bord opérationnel"}
              {tab === "batches" && "Gestion et validation des lots"}
              {tab === "review" && "Révision visuelle des Bons de sortie"}
              {tab === "sage" && "Console de préparation Sage X3"}
              {tab === "catalogue" && "Catalogue articles & Sections"}
              {tab === "admin" && "Utilisateurs & Journal d'audit"}
            </h2>
            {lastUpdated && (
              <span style={{ fontSize: "0.78rem", color: "var(--muted)" }}>
                Dernière mise à jour : {lastUpdated.toLocaleTimeString("fr-FR")}
              </span>
            )}
          </div>
          <div className="topbar-actions">
            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.85rem" }}>
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
              />
              <span>Auto-sync 30s</span>
            </label>
            <button className="btn" disabled={refreshing} onClick={() => void refreshAll()}>
              <RefreshCw size={15} /> {refreshing ? "Actualisation…" : "Actualiser"}
            </button>
          </div>
        </div>

        {fetchError && (
          <div className="alert-banner alert-danger" role="alert">
            <span>Erreur de synchronisation : {fetchError}</span>
            <button className="btn btn-sm" onClick={() => void refreshAll()}>
              Réessayer
            </button>
          </div>
        )}

        {tab === "overview" && (
          <OverviewPage
            documents={documents}
            totalDocuments={totalDocuments}
            batches={batches}
            sections={sections}
            onOpenBatch={(id) => {
              setSelectedBatchId(id);
              navigate("batches");
            }}
            onOpenDocument={(id) => {
              setSelectedDocId(id);
              navigate("review");
            }}
            onJumpReviewFilter={(statusVal) => {
              setReviewStatusFilter(statusVal);
              navigate("review");
            }}
            onJumpSage={() => navigate("sage")}
          />
        )}

        {tab === "batches" && (
          <BatchesPage
            token={token}
            batches={batches}
            documents={documents}
            selectedBatchId={selectedBatchId}
            onSelectBatch={setSelectedBatchId}
            onOpenDocument={(id) => {
              setSelectedDocId(id);
              navigate("review");
            }}
            onRefresh={refreshAll}
            onToast={pushToast}
          />
        )}

        {tab === "review" && (
          <DocumentReviewPage
            token={token}
            documents={documents}
            sections={sections}
            selectedDocumentId={selectedDocId}
            statusFilter={reviewStatusFilter}
            onStatusFilterChange={setReviewStatusFilter}
            onSelectDocument={setSelectedDocId}
            onRefresh={refreshAll}
            onToast={pushToast}
          />
        )}

        {tab === "sage" && (
          <SageConsolePage
            token={token}
            documents={documents}
            onRefresh={refreshAll}
            onToast={pushToast}
          />
        )}

        {tab === "catalogue" && (
          <CataloguePage
            token={token}
            sections={sections}
            onRefresh={refreshAll}
            onToast={pushToast}
          />
        )}

        {tab === "admin" && (
          <AdminPage token={token} currentUser={user} onToast={pushToast} />
        )}
      </main>

      {toasts.length > 0 && (
        <div className="toast-stack" aria-live="polite">
          {toasts.map((t) => (
            <div
              key={t.id}
              className={`toast ${
                t.kind === "success"
                  ? "alert-success"
                  : t.kind === "error"
                    ? "alert-danger"
                    : "alert-info"
              }`}
            >
              <span>{t.msg}</span>
              <button
                type="button"
                style={{ background: "transparent", border: "none", cursor: "pointer" }}
                onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
                aria-label="Fermer"
              >
                ×
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <AuthProvider>
        <DashboardShell />
      </AuthProvider>
    </ErrorBoundary>
  );
}
