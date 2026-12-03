import { StatusBadge } from "../components/StatusBadge";
import type { Batch, DocumentSummary, Section } from "../types/api";
import { formatDateTimeFr } from "../utils/format";

interface OverviewProps {
  documents: DocumentSummary[];
  totalDocuments: number;
  batches: Batch[];
  sections: Section[];
  onOpenBatch: (batchId: string) => void;
  onOpenDocument: (documentId: string) => void;
  onJumpReviewFilter: (statusFilter: string) => void;
  onJumpSage: () => void;
}

export function OverviewPage({
  documents,
  totalDocuments,
  batches,
  sections,
  onOpenBatch,
  onOpenDocument,
  onJumpReviewFilter,
  onJumpSage,
}: OverviewProps) {
  const needsFix = documents.filter(
    (d) => d.status === "needs_correction" || d.status === "draft"
  ).length;
  const awaitingChef = documents.filter((d) => d.status === "awaiting_manager").length;
  const preparedDrafts = documents.filter((d) => d.status === "prepared_in_sage").length;
  const registered = documents.filter((d) => d.status === "registered_in_sage").length;
  const failed = documents.filter((d) => d.status === "failed").length;

  const sectionLabel = (id: number | null) =>
    sections.find((s) => s.id === id)?.code ?? "—";

  return (
    <div>
      <div className="kpi-grid">
        <button
          type="button"
          className="card kpi-card"
          onClick={() => onJumpReviewFilter("")}
        >
          <div className="kpi-label">Total Bons</div>
          <div className="kpi-value">{totalDocuments}</div>
          <div className="kpi-sub">Voir tous les Bons →</div>
        </button>

        <button
          type="button"
          className="card kpi-card"
          onClick={() => onJumpReviewFilter("needs_correction")}
        >
          <div className="kpi-label">À vérifier magasinier</div>
          <div className="kpi-value" style={{ color: "var(--warn)" }}>
            {needsFix}
          </div>
          <div className="kpi-sub">Contrôler les saisies →</div>
        </button>

        <button
          type="button"
          className="card kpi-card"
          onClick={() => onJumpReviewFilter("awaiting_manager")}
        >
          <div className="kpi-label">En attente Chef</div>
          <div className="kpi-value" style={{ color: "var(--info)" }}>
            {awaitingChef}
          </div>
          <div className="kpi-sub">Valider avant Sage →</div>
        </button>

        <button type="button" className="card kpi-card" onClick={onJumpSage}>
          <div className="kpi-label">Brouillons Sage / Enreg.</div>
          <div className="kpi-value" style={{ color: "var(--success)" }}>
            {preparedDrafts} <span style={{ fontSize: "1rem", color: "var(--muted)" }}>/ {registered}</span>
          </div>
          <div className="kpi-sub">Finaliser dans Sage →</div>
        </button>

        <button
          type="button"
          className="card kpi-card"
          onClick={() => onJumpReviewFilter("failed")}
        >
          <div className="kpi-label">Échecs</div>
          <div className="kpi-value" style={{ color: "var(--danger)" }}>
            {failed}
          </div>
          <div className="kpi-sub">Inspecter incidents →</div>
        </button>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ marginTop: 0 }}>Lots récents (30–50 Bons)</h3>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Code Lot</th>
                <th>Titre</th>
                <th>Progression</th>
                <th>Statut</th>
                <th>Créé le</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {batches.map((b) => {
                const pct =
                  b.target_count > 0
                    ? Math.min(100, Math.round((b.document_count / b.target_count) * 100))
                    : 0;
                return (
                  <tr key={b.id}>
                    <td className="mono">
                      <strong>{b.batch_code}</strong>
                    </td>
                    <td>{b.title}</td>
                    <td style={{ minWidth: 160 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.78rem", marginBottom: 4 }}>
                        <span className="tabular">
                          <strong>{b.document_count}</strong> / {b.target_count}
                        </span>
                        <span className="tabular" style={{ color: "var(--muted)" }}>
                          {pct}%
                        </span>
                      </div>
                      <div className="progress-track">
                        <div className="progress-fill" style={{ width: `${pct}%` }} />
                      </div>
                    </td>
                    <td>
                      <StatusBadge status={b.status} />
                    </td>
                    <td>{formatDateTimeFr(b.created_at)}</td>
                    <td>
                      <button className="btn btn-sm" onClick={() => onOpenBatch(b.id)}>
                        Ouvrir
                      </button>
                    </td>
                  </tr>
                );
              })}
              {batches.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ color: "var(--muted)" }}>
                    Aucun lot créé pour le moment.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Derniers Bons de sortie</h3>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>N° Interne</th>
                <th>N° Papier</th>
                <th>Dépt.</th>
                <th>Lignes</th>
                <th>Statut</th>
                <th>Réf. Sage</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {documents.slice(0, 15).map((d) => (
                <tr key={d.id}>
                  <td className="mono">{d.document_number}</td>
                  <td className="mono">{d.paper_bon_number ?? "—"}</td>
                  <td>{sectionLabel(d.section_id)}</td>
                  <td className="tabular">
                    {d.line_count}
                    {d.needs_review_count > 0 && (
                      <span style={{ color: "var(--warn)", marginLeft: 6, fontWeight: 600 }}>
                        ({d.needs_review_count} à vérifier)
                      </span>
                    )}
                  </td>
                  <td>
                    <StatusBadge status={d.status} />
                  </td>
                  <td className="mono">{d.sage_doc_ref ?? "—"}</td>
                  <td>
                    <button className="btn btn-sm" onClick={() => onOpenDocument(d.id)}>
                      Contrôler
                    </button>
                  </td>
                </tr>
              ))}
              {documents.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ color: "var(--muted)" }}>
                    Aucun Bon scanné pour le moment.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
