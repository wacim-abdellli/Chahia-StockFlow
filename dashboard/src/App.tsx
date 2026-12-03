import { useCallback, useEffect, useState } from "react";
import { BookOpen, Bot, FileCheck2, Layers, LayoutDashboard, LogOut, RefreshCw } from "lucide-react";
import { apiClient } from "./api/client";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { BatchesPage } from "./pages/BatchesPage";
import { CataloguePage } from "./pages/CataloguePage";
import { DocumentReviewPage } from "./pages/DocumentReviewPage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SageConsolePage } from "./pages/SageConsolePage";
import type { Batch, DocumentSummary, Section } from "./types/api";

type TabKey = "overview" | "batches" | "review" | "sage" | "catalogue";

function DashboardShell() {
  const { token, user, loading, logout } = useAuth();
  const [tab, setTab] = useState<TabKey>("overview");
  const [batches, setBatches] = useState<Batch[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    if (!token) return;
    const [b, d, s] = await Promise.all([
      apiClient.listBatches(token),
      apiClient.listDocuments(token),
      apiClient.listSections(token),
    ]);
    setBatches(b);
    setDocuments(d);
    setSections(s);
  }, [token]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  if (loading) {
    return <div className="login-wrap">Chargement...</div>;
  }
  if (!token || !user) {
    return <LoginPage />;
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <h1>Chahia StockFlow</h1>
          <span>Les Abattoirs Chahia</span>
        </div>

        <button className={`nav-btn ${tab === "overview" ? "active" : ""}`} onClick={() => setTab("overview")}>
          <LayoutDashboard size={17} /> Vue générale
        </button>
        <button className={`nav-btn ${tab === "batches" ? "active" : ""}`} onClick={() => setTab("batches")}>
          <Layers size={17} /> Lots (Batches)
        </button>
        <button className={`nav-btn ${tab === "review" ? "active" : ""}`} onClick={() => setTab("review")}>
          <FileCheck2 size={17} /> Contrôle Bons
        </button>
        <button className={`nav-btn ${tab === "sage" ? "active" : ""}`} onClick={() => setTab("sage")}>
          <Bot size={17} /> Préparation Sage X3
        </button>
        <button className={`nav-btn ${tab === "catalogue" ? "active" : ""}`} onClick={() => setTab("catalogue")}>
          <BookOpen size={17} /> Catalogue Articles
        </button>

        <div style={{ marginTop: "auto", paddingTop: 16, borderTop: "1px solid rgba(255,255,255,0.12)" }}>
          <div style={{ fontSize: "0.85rem", marginBottom: 10 }}>
            <strong>{user.full_name}</strong> ({user.role_name})
          </div>
          <button className="nav-btn" style={{ width: "100%" }} onClick={logout}>
            <LogOut size={16} /> Déconnexion
          </button>
        </div>
      </aside>

      <main className="main">
        <div className="topbar">
          <h2 style={{ margin: 0 }}>
            {tab === "overview" && "Tableau de bord opérationnel"}
            {tab === "batches" && "Gestion et validation des lots"}
            {tab === "review" && "Révision visuelle des Bons de sortie"}
            {tab === "sage" && "Console de préparation Sage X3"}
            {tab === "catalogue" && "Catalogue articles autorisés"}
          </h2>
          <button className="btn" onClick={() => void refreshAll()}>
            <RefreshCw size={15} /> Actualiser
          </button>
        </div>

        {tab === "overview" && (
          <OverviewPage
            documents={documents}
            batches={batches}
            onOpenBatch={(id) => {
              setSelectedBatchId(id);
              setTab("batches");
            }}
            onOpenDocument={(id) => {
              setSelectedDocId(id);
              setTab("review");
            }}
          />
        )}
        {tab === "batches" && (
          <BatchesPage
            token={token}
            batches={batches}
            selectedBatchId={selectedBatchId}
            onSelectBatch={setSelectedBatchId}
            onOpenDocument={(id) => {
              setSelectedDocId(id);
              setTab("review");
            }}
            onRefresh={() => void refreshAll()}
          />
        )}
        {tab === "review" && (
          <DocumentReviewPage
            token={token}
            documents={documents}
            sections={sections}
            selectedDocumentId={selectedDocId}
            onSelectDocument={setSelectedDocId}
            onRefresh={() => void refreshAll()}
          />
        )}
        {tab === "sage" && (
          <SageConsolePage
            token={token}
            documents={documents}
            onRefresh={() => void refreshAll()}
          />
        )}
        {tab === "catalogue" && <CataloguePage token={token} />}
      </main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <DashboardShell />
    </AuthProvider>
  );
}
