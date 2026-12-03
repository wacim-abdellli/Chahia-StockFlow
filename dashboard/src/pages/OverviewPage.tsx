import { StatusBadge } from "../components/StatusBadge";
import type { Batch, DocumentSummary } from "../types/api";

interface OverviewProps {
  documents: DocumentSummary[];
  batches: Batch[];
  onOpenBatch: (batchId: string) => void;
  onOpenDocument: (documentId: string) => void;
}

export function OverviewPage({
  documents,
  batches,
  onOpenBatch,
  onOpenDocument,
}: OverviewProps) {
  const received = documents.length;
  const awaitingCorrection = documents.filter((d) => d.status === "needs_correction").length;
  const readyForSage = documents.filter((d) => d.status === "awaiting_manager").length;
  const prepared = documents.filter(
    (d) => d.status === "prepared_in_sage" || d.status === "registered_in_sage"
  ).length;
  const failed = documents.filter((d) => d.status === "failed").length;

  return (
    <div>
      <div className="kpi-grid">
        <div className="card">
          <div className="kpi-label">Bons reçus</div>
          <div className="kpi-value">{received}</div>
        </div>
        <div className="card">
          <div className="kpi-label">À corriger</div>
          <div className="kpi-value" style={{ color: "var(--warn)" }}>
            {awaitingCorrection}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Prêts pour Sage</div>
          <div className="kpi-value" style={{ color: "var(--info)" }}>
            {readyForSage}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Préparés / Enregistrés</div>
          <div className="kpi-value" style={{ color: "var(--success)" }}>
            {prepared}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Échecs</div>
          <div className="kpi-value" style={{ color: "var(--danger)" }}>
            {failed}
          </div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ marginTop: 0 }}>Lots récents (30–50 Bons)</h3>
        <table className="table">
          <thead>
            <tr>
              <th>Code Lot</th>
              <th>Titre</th>
              <th>Cible</th>
              <th>Statut</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {batches.map((b) => (
              <tr key={b.id}>
                <td>
                  <strong>{b.batch_code}</strong>
                </td>
                <td>{b.title}</td>
                <td>{b.target_count}</td>
                <td>
                  <StatusBadge status={b.status} />
                </td>
                <td>
                  <button className="btn" onClick={() => onOpenBatch(b.id)}>
                    Ouvrir
                  </button>
                </td>
              </tr>
            ))}
            {batches.length === 0 && (
              <tr>
                <td colSpan={5} style={{ color: "var(--muted)" }}>
                  Aucun lot créé pour le moment.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Derniers Bons de sortie</h3>
        <table className="table">
          <thead>
            <tr>
              <th>N° Interne</th>
              <th>N° Papier</th>
              <th>Lignes</th>
              <th>Statut</th>
              <th>Réf. Sage</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {documents.slice(0, 15).map((d) => (
              <tr key={d.id}>
                <td>{d.document_number}</td>
                <td>{d.paper_bon_number ?? "—"}</td>
                <td>
                  {d.line_count}
                  {d.needs_review_count > 0 && (
                    <span style={{ color: "var(--warn)", marginLeft: 6 }}>
                      ({d.needs_review_count} à vérifier)
                    </span>
                  )}
                </td>
                <td>
                  <StatusBadge status={d.status} />
                </td>
                <td>{d.sage_doc_ref ?? "—"}</td>
                <td>
                  <button className="btn" onClick={() => onOpenDocument(d.id)}>
                    Contrôler
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
