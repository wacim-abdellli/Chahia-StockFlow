import { useEffect, useState } from "react";
import { Download, FileSpreadsheet, Play, Plus, Trash2 } from "lucide-react";
import { apiClient } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { StatusBadge } from "../components/StatusBadge";
import type { Batch, BatchDetail, DocumentSummary, SageBatchReport } from "../types/api";
import { exportFrenchCsv } from "../utils/format";

interface BatchesPageProps {
  token: string;
  batches: Batch[];
  documents: DocumentSummary[];
  selectedBatchId: string | null;
  onSelectBatch: (batchId: string) => void;
  onOpenDocument: (docId: string) => void;
  onRefresh: () => Promise<void>;
  onToast: (kind: "success" | "error" | "info", msg: string) => void;
}

const BATCH_STEPS = [
  { key: "open", label: "1. Ouvert (collecte)" },
  { key: "in_review", label: "2. Soumis au Chef" },
  { key: "approved_for_sage", label: "3. Approuvé" },
  { key: "prepared", label: "4. Brouillons Sage prêts" },
  { key: "completed", label: "5. Clôturé" },
];

export function BatchesPage({
  token,
  batches,
  documents,
  selectedBatchId,
  onSelectBatch,
  onOpenDocument,
  onRefresh,
  onToast,
}: BatchesPageProps) {
  const activeId = selectedBatchId ?? batches[0]?.id ?? null;
  const [detail, setDetail] = useState<BatchDetail | null>(null);
  const [report, setReport] = useState<SageBatchReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newTitle, setNewTitle] = useState("Lot Chef Dépôt");
  const [newTarget, setNewTarget] = useState("40");

  const [attachDocId, setAttachDocId] = useState("");
  const [approveOpen, setApproveOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [prepareOpen, setPrepareOpen] = useState(false);

  // Clear report only when switching to a DIFFERENT batch id
  useEffect(() => {
    setError(null);
    setReport((prev) => (prev && prev.batch_id === activeId ? prev : null));
  }, [activeId]);

  useEffect(() => {
    if (!activeId) {
      setDetail(null);
      return;
    }
    const ctrl = new AbortController();
    apiClient
      .getBatchDetail(token, activeId, ctrl.signal)
      .then(setDetail)
      .catch((e) => {
        if (!ctrl.signal.aborted) {
          setError(e instanceof Error ? e.message : "Erreur de chargement du lot");
        }
      });
    return () => ctrl.abort();
  }, [token, activeId, batches]);

  const verifiedUnbatched = documents.filter((d) => d.status === "verified");

  const handleCreateBatch = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await apiClient.createBatch(
        token,
        newTitle.trim() || "Lot Chef",
        Math.min(100, Math.max(1, Number(newTarget) || 40))
      );
      setShowCreateModal(false);
      onToast("success", `Lot ${created.batch_code} créé.`);
      await onRefresh();
      onSelectBatch(created.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Création impossible");
    } finally {
      setBusy(false);
    }
  };

  const handleAttachDoc = async () => {
    if (!detail || !attachDocId) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.addDocumentToBatch(token, detail.batch.id, attachDocId);
      setDetail(updated);
      setAttachDocId("");
      onToast("success", "Bon ajouté au lot.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Ajout impossible");
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveDoc = async (docId: string) => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.removeDocumentFromBatch(token, detail.batch.id, docId);
      setDetail(updated);
      onToast("info", "Bon retiré du lot.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Retrait impossible");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitBatch = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.submitBatch(token, detail.batch.id);
      setDetail(updated);
      setSubmitOpen(false);
      onToast("success", "Lot verrouillé et soumis pour validation.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Soumission refusée");
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async (comment: string) => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.approveBatch(
        token,
        detail.batch.id,
        comment || "Lot approuvé par le Chef de Dépôt"
      );
      setDetail(updated);
      setApproveOpen(false);
      onToast("success", "Lot approuvé pour préparation Sage X3.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approbation refusée");
    } finally {
      setBusy(false);
    }
  };

  const handlePrepareSage = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient.prepareSageBatch(token, detail.batch.id);
      const [updated, prepReport] = await Promise.all([
        apiClient.getBatchDetail(token, detail.batch.id),
        apiClient.getSageBatchReport(token, detail.batch.id),
      ]);
      setDetail(updated);
      setReport(prepReport);
      setPrepareOpen(false);
      onToast("success", "Préparation Sage terminée. Vérifiez avant Enregistrer.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur Sage X3");
    } finally {
      setBusy(false);
    }
  };

  const handleLoadReport = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const loaded = await apiClient.getSageBatchReport(token, detail.batch.id);
      setReport(loaded);
      onToast("info", `Rapport ${loaded.batch_code} chargé.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur rapport lot");
    } finally {
      setBusy(false);
    }
  };

  const handleExportCsv = () => {
    if (!report) return;
    exportFrenchCsv(
      `${report.batch_code}_rapport.csv`,
      ["Bon Interne", "Bon Papier", "Statut", "Lignes", "Réf Sage", "Tentatives", "Erreur"],
      report.items.map((it) => [
        it.document_number,
        it.paper_bon_number ?? "",
        it.status,
        it.line_count,
        it.sage_doc_ref ?? "",
        it.attempt_count,
        it.last_error ?? "",
      ])
    );
    onToast("success", `Export CSV ${report.batch_code}_rapport.csv téléchargé.`);
  };

  const stepOrder = ["open", "in_review", "approved_for_sage", "preparing", "prepared", "completed"];
  const curStepIdx = detail ? stepOrder.indexOf(detail.batch.status) : -1;

  return (
    <div className="batches-grid">
      <div className="card">
        <div className="topbar" style={{ marginBottom: 12 }}>
          <h3 style={{ margin: 0 }}>Lots ({batches.length})</h3>
          <button className="btn btn-sm btn-primary" onClick={() => setShowCreateModal(true)}>
            <Plus size={15} /> Nouveau
          </button>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {batches.map((b) => (
            <button
              key={b.id}
              className="btn"
              style={{
                justifyContent: "space-between",
                borderColor: b.id === activeId ? "var(--primary)" : "var(--border-strong)",
                background: b.id === activeId ? "#ecfdf5" : "var(--surface)",
              }}
              onClick={() => onSelectBatch(b.id)}
            >
              <span className="mono" style={{ textAlign: "left" }}>
                <strong>{b.batch_code}</strong>
                <div style={{ fontSize: "0.74rem", color: "var(--muted)" }}>
                  {b.document_count}/{b.target_count} Bons
                </div>
              </span>
              <StatusBadge status={b.status} />
            </button>
          ))}
          {batches.length === 0 && (
            <p style={{ color: "var(--muted)", margin: 0 }}>Aucun lot disponible.</p>
          )}
        </div>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div className="card">
          {!detail ? (
            <p style={{ color: "var(--muted)" }}>Sélectionnez un lot pour voir le détail.</p>
          ) : (
            <>
              <div className="topbar">
                <div>
                  <h2 className="mono" style={{ margin: 0 }}>
                    {detail.batch.batch_code}
                  </h2>
                  <span style={{ color: "var(--muted)", fontSize: "0.9rem" }}>
                    {detail.batch.title} — Contributeurs :{" "}
                    <strong>{detail.contributor_usernames.join(", ") || "—"}</strong>
                  </span>
                </div>
                <div className="topbar-actions">
                  {detail.batch.status === "open" && detail.counts.total > 0 && (
                    <button
                      className="btn btn-accent"
                      disabled={busy}
                      onClick={() => setSubmitOpen(true)}
                    >
                      Soumettre pour validation
                    </button>
                  )}
                  {detail.batch.status === "in_review" && (
                    <button
                      className="btn btn-primary"
                      disabled={busy}
                      onClick={() => setApproveOpen(true)}
                    >
                      Approuver le lot
                    </button>
                  )}
                  {(detail.batch.status === "approved_for_sage" ||
                    detail.batch.status === "partial_failure") && (
                    <button
                      className="btn btn-primary"
                      disabled={busy}
                      onClick={() => setPrepareOpen(true)}
                    >
                      <Play size={15} />{" "}
                      {detail.batch.status === "partial_failure"
                        ? "Reprendre préparation Sage X3"
                        : "Préparer dans Sage X3"}
                    </button>
                  )}
                  <button className="btn" disabled={busy} onClick={handleLoadReport}>
                    <FileSpreadsheet size={15} /> Rapport lot
                  </button>
                  {report && report.batch_id === detail.batch.id && (
                    <button className="btn" onClick={handleExportCsv}>
                      <Download size={15} /> Exporter CSV
                    </button>
                  )}
                </div>
              </div>

              <div className="stepper">
                {BATCH_STEPS.map((st, idx) => {
                  const stIdx = stepOrder.indexOf(st.key);
                  const cls =
                    detail.batch.status === st.key
                      ? "current"
                      : curStepIdx > stIdx
                        ? "done"
                        : "";
                  return (
                    <span key={st.key} className={`step-pill ${cls}`}>
                      {idx === 0 || cls !== "done" ? st.label : `✓ ${st.label}`}
                    </span>
                  );
                })}
                {detail.batch.status === "partial_failure" && (
                  <span className="step-pill" style={{ background: "var(--danger-bg)", color: "var(--danger)" }}>
                    Reprise requise
                  </span>
                )}
              </div>

              {error && (
                <div className="alert-banner alert-danger" role="alert">
                  <span>{error}</span>
                </div>
              )}

              {detail.duplicate_warnings.map((w, idx) => (
                <div key={`dup-${idx}`} className="alert-banner alert-warn">
                  <span>Alerte doublon : {w}</span>
                </div>
              ))}

              <div className="kpi-grid">
                <div className="card">
                  <div className="kpi-label">Total Bons</div>
                  <div className="kpi-value">{detail.counts.total}</div>
                </div>
                <div className="card">
                  <div className="kpi-label">En attente Chef</div>
                  <div className="kpi-value">{detail.counts.awaiting_manager}</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Préparés Sage</div>
                  <div className="kpi-value">{detail.counts.prepared_in_sage}</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Enregistrés</div>
                  <div className="kpi-value" style={{ color: "var(--success)" }}>
                    {detail.counts.registered_in_sage}
                  </div>
                </div>
                <div className="card">
                  <div className="kpi-label">Échecs / Rejets</div>
                  <div className="kpi-value" style={{ color: "var(--danger)" }}>
                    {detail.counts.failed + detail.counts.rejected}
                  </div>
                </div>
              </div>

              {detail.batch.status === "open" && verifiedUnbatched.length > 0 && (
                <div
                  style={{
                    display: "flex",
                    gap: 8,
                    marginBottom: 14,
                    padding: 10,
                    background: "var(--surface-alt)",
                    borderRadius: 8,
                    border: "1px solid var(--border)",
                    flexWrap: "wrap",
                  }}
                >
                  <select
                    value={attachDocId}
                    onChange={(e) => setAttachDocId(e.target.value)}
                    style={{ flex: 1, minWidth: 220 }}
                  >
                    <option value="">Ajouter un Bon vérifié à ce lot…</option>
                    {verifiedUnbatched.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.document_number} ({d.line_count} lignes)
                      </option>
                    ))}
                  </select>
                  <button
                    className="btn btn-primary btn-sm"
                    disabled={!attachDocId || busy}
                    onClick={handleAttachDoc}
                  >
                    Ajouter au lot
                  </button>
                </div>
              )}

              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Bon Interne</th>
                      <th>Bon Papier</th>
                      <th>Lignes</th>
                      <th>Statut</th>
                      <th>Réf. Sage</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.documents.map((doc) => (
                      <tr key={doc.id}>
                        <td className="mono">{doc.document_number}</td>
                        <td className="mono">{doc.paper_bon_number ?? "—"}</td>
                        <td className="tabular">{doc.line_count}</td>
                        <td>
                          <StatusBadge status={doc.status} />
                        </td>
                        <td className="mono">{doc.sage_doc_ref ?? "—"}</td>
                        <td>
                          <div style={{ display: "flex", gap: 6 }}>
                            <button
                              className="btn btn-sm"
                              onClick={() => onOpenDocument(doc.id)}
                            >
                              Inspecter
                            </button>
                            {detail.batch.status === "open" && (
                              <button
                                className="btn btn-sm"
                                title="Retirer du lot"
                                disabled={busy}
                                onClick={() => handleRemoveDoc(doc.id)}
                              >
                                <Trash2 size={14} color="#b91c1c" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                    {detail.documents.length === 0 && (
                      <tr>
                        <td colSpan={6} style={{ color: "var(--muted)" }}>
                          Aucun Bon dans ce lot.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>

        {report && detail && report.batch_id === detail.batch.id && (
          <div className="card">
            <div className="topbar" style={{ marginBottom: 10 }}>
              <div>
                <h3 style={{ margin: 0 }}>
                  Rapport de préparation Sage X3 — <span className="mono">{report.batch_code}</span>
                </h3>
                <span style={{ fontSize: "0.85rem", color: "var(--muted)" }}>
                  {report.can_resume
                    ? "Reprise requise : certains Bons restent à préparer ou relancer."
                    : "Tous les Bons actifs du lot sont prêts ou enregistrés."}
                </span>
              </div>
              <button className="btn btn-sm" onClick={handleExportCsv}>
                <Download size={14} /> Exporter CSV Excel
              </button>
            </div>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Bon Interne</th>
                    <th>Bon Papier</th>
                    <th>Statut</th>
                    <th>Lignes</th>
                    <th>Réf. Sage</th>
                    <th>Tentatives</th>
                    <th>Dernière erreur</th>
                  </tr>
                </thead>
                <tbody>
                  {report.items.map((it) => (
                    <tr key={it.document_id}>
                      <td className="mono">{it.document_number}</td>
                      <td className="mono">{it.paper_bon_number ?? "—"}</td>
                      <td>
                        <StatusBadge status={it.status} />
                      </td>
                      <td className="tabular">{it.line_count}</td>
                      <td className="mono">{it.sage_doc_ref ?? "—"}</td>
                      <td className="tabular">{it.attempt_count}</td>
                      <td style={{ color: "var(--danger)" }}>{it.last_error ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {showCreateModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3 style={{ marginTop: 0 }}>Créer un nouveau lot</h3>
            <div className="field">
              <label>Libellé du lot</label>
              <input value={newTitle} onChange={(e) => setNewTitle(e.target.value)} />
            </div>
            <div className="field">
              <label>Objectif Bons (30–50 recommandé)</label>
              <input
                type="number"
                min={1}
                max={100}
                value={newTarget}
                onChange={(e) => setNewTarget(e.target.value)}
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
              <button className="btn" disabled={busy} onClick={() => setShowCreateModal(false)}>
                Annuler
              </button>
              <button className="btn btn-primary" disabled={busy} onClick={handleCreateBatch}>
                Créer le lot
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmModal
        open={submitOpen}
        title="Soumettre ce lot pour validation ?"
        description={`Le lot ${detail?.batch.batch_code ?? ""} (${detail?.counts.total ?? 0} Bons) sera verrouillé pour l'étape de contrôle Chef.`}
        confirmLabel="Soumettre au Chef"
        busy={busy}
        onCancel={() => setSubmitOpen(false)}
        onConfirm={() => void handleSubmitBatch()}
      />

      <ConfirmModal
        open={approveOpen}
        title="Approuver le lot pour Sage X3 ?"
        description={
          <>
            Lot <strong className="mono">{detail?.batch.batch_code}</strong> ({detail?.counts.total ?? 0}{" "}
            Bons).
            {detail && detail.duplicate_warnings.length > 0 && (
              <div className="alert-banner alert-warn" style={{ marginTop: 10, marginBottom: 0 }}>
                Attention : {detail.duplicate_warnings.length} alerte(s) doublon détectée(s).
              </div>
            )}
          </>
        }
        confirmLabel="Approuver le lot"
        inputLabel="Commentaire d'approbation (optionnel)"
        inputDefault="Lot vérifié et approuvé par le Chef de Dépôt"
        busy={busy}
        onCancel={() => setApproveOpen(false)}
        onConfirm={(comment) => void handleApprove(comment)}
      />

      <ConfirmModal
        open={prepareOpen}
        title="Lancer la préparation dans Sage X3 ?"
        description="L'agent va créer un brouillon Sorties diverses indépendant par Bon dans Sage X3, et s'arrêtera avant le clic final « Enregistrer »."
        confirmLabel="Lancer préparation Sage"
        busy={busy}
        onCancel={() => setPrepareOpen(false)}
        onConfirm={() => void handlePrepareSage()}
      />
    </div>
  );
}
