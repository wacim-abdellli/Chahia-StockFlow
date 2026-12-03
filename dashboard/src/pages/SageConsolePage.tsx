import { useCallback, useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { StatusBadge } from "../components/StatusBadge";
import type { DocumentSummary, SageMovement, SageSessionStatus } from "../types/api";
import { formatDateTimeFr } from "../utils/format";

interface SageConsoleProps {
  token: string;
  documents: DocumentSummary[];
  onRefresh: () => Promise<void>;
  onToast: (kind: "success" | "error" | "info", msg: string) => void;
}

export function SageConsolePage({
  token,
  documents,
  onRefresh,
  onToast,
}: SageConsoleProps) {
  const [session, setSession] = useState<SageSessionStatus | null>(null);
  const [movements, setMovements] = useState<SageMovement[]>([]);
  const [busyDocId, setBusyDocId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [registerTarget, setRegisterTarget] = useState<DocumentSummary | null>(null);
  const [expandedLogId, setExpandedLogId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [sess, movs] = await Promise.all([
        apiClient.getSageSession(token),
        apiClient.listSageMovements(token),
      ]);
      setSession(sess);
      setMovements(movs);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur de chargement Sage");
    }
  }, [token]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleFullRefresh = async () => {
    await Promise.all([loadData(), onRefresh()]);
  };

  const handleRetry = async (docId: string) => {
    setBusyDocId(docId);
    setError(null);
    try {
      const mov = await apiClient.retrySageDocument(token, docId);
      await onRefresh();
      await loadData();
      onToast(
        "info",
        `Statut après vérification Sage : ${mov.status} (${mov.sage_doc_ref ?? "—"})`
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Échec de la relance sécurisée");
    } finally {
      setBusyDocId(null);
    }
  };

  const handleMarkRegistered = async (doc: DocumentSummary, refInput: string) => {
    setBusyDocId(doc.id);
    setError(null);
    try {
      await apiClient.markDocumentRegistered(
        token,
        doc.id,
        refInput || doc.sage_doc_ref || undefined,
        "Enregistrement final validé dans Sage X3 par le Chef"
      );
      setRegisterTarget(null);
      await onRefresh();
      await loadData();
      onToast("success", `Bon ${doc.document_number} enregistré dans Sage X3.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur de réconciliation");
    } finally {
      setBusyDocId(null);
    }
  };

  const docMap = new Map(documents.map((d) => [d.id, d]));

  const sageDocs = documents.filter((d) =>
    [
      "awaiting_manager",
      "preparing_in_sage",
      "prepared_in_sage",
      "registered_in_sage",
      "failed",
    ].includes(d.status)
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="card">
        <div className="topbar" style={{ marginBottom: 8 }}>
          <h3 style={{ margin: 0 }}>Session Agent Sage X3</h3>
          <button className="btn btn-sm" onClick={() => void handleFullRefresh()}>
            Actualiser Sage
          </button>
        </div>
        {session ? (
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <StatusBadge status={session.is_authenticated ? "active" : "locked"} />
            <span>
              Environnement : <strong>{session.environment}</strong> | UI Map vérifiée :{" "}
              <strong>{session.ui_map_verified ? "Oui" : "Non"}</strong>
            </span>
            <span style={{ color: "var(--muted)" }}>{session.message}</span>
          </div>
        ) : (
          <span style={{ color: "var(--muted)" }}>Vérification en cours…</span>
        )}
      </div>

      {error && (
        <div className="alert-banner alert-danger" role="alert">
          <span>{error}</span>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>
          Suivi par Bon (L&apos;agent ne clique jamais sur Enregistrer)
        </h3>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Bon Interne</th>
                <th>Bon Papier</th>
                <th>Statut</th>
                <th>Référence Sage</th>
                <th>Contrôle Chef</th>
              </tr>
            </thead>
            <tbody>
              {sageDocs.map((doc) => (
                <tr key={doc.id}>
                  <td className="mono">{doc.document_number}</td>
                  <td className="mono">{doc.paper_bon_number ?? "—"}</td>
                  <td>
                    <StatusBadge status={doc.status} />
                  </td>
                  <td className="mono">{doc.sage_doc_ref ?? "—"}</td>
                  <td>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      {doc.status === "failed" && (
                        <button
                          className="btn btn-sm"
                          disabled={busyDocId === doc.id}
                          onClick={() => void handleRetry(doc.id)}
                        >
                          {busyDocId === doc.id ? "Relance…" : "Vérifier & Relancer"}
                        </button>
                      )}
                      {doc.status === "prepared_in_sage" && (
                        <button
                          className="btn btn-sm btn-primary"
                          disabled={busyDocId === doc.id}
                          onClick={() => setRegisterTarget(doc)}
                        >
                          Confirmer Enregistrement Final
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {sageDocs.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ color: "var(--muted)" }}>
                    Aucun Bon en attente ou préparé dans Sage.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Journal d&apos;exécution Sage ({movements.length})</h3>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Bon</th>
                <th>Tentative</th>
                <th>Statut</th>
                <th>Réf. Sage</th>
                <th>Erreur</th>
                <th>Horodatage</th>
                <th>Détails</th>
              </tr>
            </thead>
            <tbody>
              {movements.map((m) => {
                const doc = docMap.get(m.document_id);
                const isOpen = expandedLogId === m.id;
                return (
                  <tr key={m.id}>
                    <td className="mono">{doc?.document_number ?? m.document_id.slice(0, 8)}</td>
                    <td className="tabular">#{m.attempt_number}</td>
                    <td>
                      <StatusBadge status={m.status} />
                    </td>
                    <td className="mono">{m.sage_doc_ref ?? "—"}</td>
                    <td style={{ color: "var(--danger)" }}>{m.error_message ?? "—"}</td>
                    <td>{formatDateTimeFr(m.created_at)}</td>
                    <td>
                      <button
                        className="btn btn-sm"
                        onClick={() => setExpandedLogId(isOpen ? null : m.id)}
                      >
                        {isOpen ? "Masquer" : "Journal"}
                      </button>
                      {isOpen && (
                        <pre
                          className="mono"
                          style={{
                            fontSize: "0.75rem",
                            marginTop: 8,
                            padding: 8,
                            background: "var(--surface-alt)",
                            borderRadius: 6,
                            maxWidth: 360,
                            overflowX: "auto",
                          }}
                        >
                          {JSON.stringify(m.execution_log, null, 2)}
                        </pre>
                      )}
                    </td>
                  </tr>
                );
              })}
              {movements.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ color: "var(--muted)" }}>
                    Aucune exécution Sage enregistrée.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <ConfirmModal
        open={registerTarget !== null}
        title="Confirmer l'enregistrement final dans Sage X3"
        description={`Confirmez que vous avez cliqué sur « Enregistrer » dans Sage X3 pour ${registerTarget?.document_number ?? ""}. Cette action est définitive.`}
        confirmLabel="Valider Enregistrement"
        inputLabel="Référence document Sage X3 *"
        inputDefault={registerTarget?.sage_doc_ref ?? ""}
        inputPlaceholder="Ex: SDV-2026-0042"
        inputRequired
        busy={registerTarget !== null && busyDocId === registerTarget.id}
        onCancel={() => setRegisterTarget(null)}
        onConfirm={(val) => {
          if (registerTarget) void handleMarkRegistered(registerTarget, val);
        }}
      />
    </div>
  );
}
