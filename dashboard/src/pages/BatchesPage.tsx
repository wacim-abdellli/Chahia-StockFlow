import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import type { Batch, BatchDetail, SageBatchReport } from "../types/api";

interface BatchesProps {
  token: string;
  batches: Batch[];
  selectedBatchId: string | null;
  onSelectBatch: (id: string) => void;
  onOpenDocument: (docId: string) => void;
  onRefresh: () => void;
}

export function BatchesPage({
  token,
  batches,
  selectedBatchId,
  onSelectBatch,
  onOpenDocument,
  onRefresh,
}: BatchesProps) {
  const [detail, setDetail] = useState<BatchDetail | null>(null);
  const [report, setReport] = useState<SageBatchReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const activeId = selectedBatchId ?? batches[0]?.id ?? null;

  useEffect(() => {
    setReport(null);
    if (!activeId) {
      setDetail(null);
      return;
    }
    apiClient
      .getBatchDetail(token, activeId)
      .then(setDetail)
      .catch((e) => setError(e instanceof Error ? e.message : "Erreur de chargement"));
  }, [token, activeId, batches]);

  const handleApprove = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await apiClient.approveBatch(
        token,
        detail.batch.id,
        "Approuvé par le Chef pour préparation Sage"
      );
      setDetail(updated);
      setMessage("Lot approuvé pour la préparation Sage X3.");
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur lors de l'approbation");
    } finally {
      setBusy(false);
    }
  };

  const handlePrepareSage = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiClient.prepareSageBatch(token, detail.batch.id);
      const [updated, prepReport] = await Promise.all([
        apiClient.getBatchDetail(token, detail.batch.id),
        apiClient.getSageBatchReport(token, detail.batch.id),
      ]);
      setDetail(updated);
      setReport(prepReport);
      setMessage("Préparation des brouillons Sage terminée. Vérifiez avant Enregistrer.");
      onRefresh();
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
      setReport(await apiClient.getSageBatchReport(token, detail.batch.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur rapport lot");
    } finally {
      setBusy(false);
    }
  };

  const handleExportCsv = () => {
    if (!report) return;
    const rows = [
      ["Bon Interne", "Bon Papier", "Statut", "Lignes", "Ref Sage", "Tentatives", "Erreur"].join(";"),
      ...report.items.map((it) =>
        [
          it.document_number,
          it.paper_bon_number ?? "",
          it.status,
          String(it.line_count),
          it.sage_doc_ref ?? "",
          String(it.attempt_count),
          (it.last_error ?? "").replaceAll(";", ","),
        ].join(";")
      ),
    ];
    const blob = new Blob([rows.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${report.batch_code}_rapport.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ display: "grid", gridTemplateColumns: "320px 1fr", gap: 18 }}>
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Lots</h3>
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {batches.map((b) => (
            <button
              key={b.id}
              className="btn"
              style={{
                justifyContent: "space-between",
                borderColor: b.id === activeId ? "var(--primary)" : "var(--border)",
                background: b.id === activeId ? "var(--info-bg)" : "var(--surface)",
              }}
              onClick={() => onSelectBatch(b.id)}
            >
              <span>{b.batch_code}</span>
              <StatusBadge status={b.status} />
            </button>
          ))}
        </div>
      </div>

      <div className="card">
        {!detail ? (
          <p style={{ color: "var(--muted)" }}>Sélectionnez un lot pour voir le détail.</p>
        ) : (
          <>
            <div className="topbar">
              <div>
                <h2 style={{ margin: 0 }}>{detail.batch.batch_code}</h2>
                <span style={{ color: "var(--muted)", fontSize: "0.9rem" }}>
                  {detail.batch.title} — Contributeurs:{" "}
                  {detail.contributor_usernames.join(", ") || "—"}
                </span>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                {detail.batch.status === "in_review" && (
                  <button className="btn btn-primary" disabled={busy} onClick={handleApprove}>
                    Approuver le lot
                  </button>
                )}
                {(detail.batch.status === "approved_for_sage" ||
                  detail.batch.status === "partial_failure") && (
                  <button className="btn btn-primary" disabled={busy} onClick={handlePrepareSage}>
                    Préparer dans Sage X3
                  </button>
                )}
                <button className="btn" disabled={busy} onClick={handleLoadReport}>
                  Rapport lot
                </button>
                {report && report.batch_id === detail.batch.id && (
                  <button className="btn" onClick={handleExportCsv}>
                    Exporter CSV
                  </button>
                )}
              </div>
            </div>

            {message && <div className="alert-banner badge-ok">{message}</div>}
            {error && <div className="alert-banner alert-danger">{error}</div>}
            {detail.duplicate_warnings.map((w, idx) => (
              <div key={idx} className="alert-banner alert-warn">
                Alerte doublon: {w}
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
                <div className="kpi-value">{detail.counts.registered_in_sage}</div>
              </div>
              <div className="card">
                <div className="kpi-label">Échecs / Rejets</div>
                <div className="kpi-value" style={{ color: "var(--danger)" }}>
                  {detail.counts.failed + detail.counts.rejected}
                </div>
              </div>
            </div>

            <table className="table">
              <thead>
                <tr>
                  <th>Bon Interne</th>
                  <th>N° Papier</th>
                  <th>Lignes</th>
                  <th>Statut</th>
                  <th>Réf. Sage</th>
                  <th>Contrôle</th>
                </tr>
              </thead>
              <tbody>
                {detail.documents.map((doc) => (
                  <tr key={doc.id}>
                    <td>{doc.document_number}</td>
                    <td>{doc.paper_bon_number ?? "—"}</td>
                    <td>{doc.line_count}</td>
                    <td>
                      <StatusBadge status={doc.status} />
                    </td>
                    <td>{doc.sage_doc_ref ?? "—"}</td>
                    <td>
                      <button className="btn" onClick={() => onOpenDocument(doc.id)}>
                        Examiner
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
    </div>
  );
}
