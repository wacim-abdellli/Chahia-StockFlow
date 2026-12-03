import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import type { DocumentSummary, SageMovement, SageSessionStatus } from "../types/api";

interface SageConsoleProps {
  token: string;
  documents: DocumentSummary[];
  onRefresh: () => void;
}

export function SageConsolePage({ token, documents, onRefresh }: SageConsoleProps) {
  const [session, setSession] = useState<SageSessionStatus | null>(null);
  const [movements, setMovements] = useState<SageMovement[]>([]);
  const [busyDocId, setBusyDocId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = async () => {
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
  };

  useEffect(() => {
    void loadData();
  }, [token]);

  const handleRetry = async (docId: string) => {
    setBusyDocId(docId);
    setError(null);
    setNotice(null);
    try {
      const mov = await apiClient.retrySageDocument(token, docId);
      setNotice(`Statut après vérification Sage: ${mov.status} (${mov.sage_doc_ref ?? "—"})`);
      await loadData();
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Échec de la relance sécurisée");
    } finally {
      setBusyDocId(null);
    }
  };

  const handleMarkRegistered = async (doc: DocumentSummary) => {
    setBusyDocId(doc.id);
    setError(null);
    setNotice(null);
    try {
      await apiClient.markDocumentRegistered(
        token,
        doc.id,
        doc.sage_doc_ref ?? undefined,
        "Enregistrement final validé dans Sage X3 par le Chef"
      );
      setNotice(`Bon ${doc.document_number} marqué enregistré dans Sage X3.`);
      await loadData();
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur de réconciliation");
    } finally {
      setBusyDocId(null);
    }
  };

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
          <button className="btn" onClick={loadData}>
            Actualiser
          </button>
        </div>
        {session ? (
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <StatusBadge status={session.is_authenticated ? "active" : "locked"} />
            <span>
              Environnement: <strong>{session.environment}</strong> | UI Map vérifiée:{" "}
              <strong>{session.ui_map_verified ? "Oui" : "Non"}</strong>
            </span>
            <span style={{ color: "var(--muted)" }}>{session.message}</span>
          </div>
        ) : (
          <span style={{ color: "var(--muted)" }}>Vérification en cours...</span>
        )}
      </div>

      {error && <div className="alert-banner alert-danger">{error}</div>}
      {notice && <div className="alert-banner badge-ok">{notice}</div>}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>
          Suivi de préparation par Bon (L&apos;agent ne clique jamais sur Enregistrer)
        </h3>
        <table className="table">
          <thead>
            <tr>
              <th>Bon</th>
              <th>Statut</th>
              <th>Référence Sage</th>
              <th>Contrôle Chef</th>
            </tr>
          </thead>
          <tbody>
            {sageDocs.map((doc) => (
              <tr key={doc.id}>
                <td>{doc.document_number}</td>
                <td>
                  <StatusBadge status={doc.status} />
                </td>
                <td>{doc.sage_doc_ref ?? "—"}</td>
                <td style={{ display: "flex", gap: 8 }}>
                  {doc.status === "failed" && (
                    <button
                      className="btn"
                      disabled={busyDocId === doc.id}
                      onClick={() => handleRetry(doc.id)}
                    >
                      Vérifier &amp; Relancer
                    </button>
                  )}
                  {doc.status === "prepared_in_sage" && (
                    <button
                      className="btn btn-primary"
                      disabled={busyDocId === doc.id}
                      onClick={() => handleMarkRegistered(doc)}
                    >
                      Confirmer Enregistrement Final
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {sageDocs.length === 0 && (
              <tr>
                <td colSpan={4} style={{ color: "var(--muted)" }}>
                  Aucun Bon en attente ou préparé dans Sage.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Journal d&apos;exécution Sage</h3>
        <table className="table">
          <thead>
            <tr>
              <th>Tentative</th>
              <th>Statut</th>
              <th>Réf. Sage</th>
              <th>Erreur</th>
              <th>Horodatage</th>
            </tr>
          </thead>
          <tbody>
            {movements.map((m) => (
              <tr key={m.id}>
                <td>#{m.attempt_number}</td>
                <td>
                  <StatusBadge status={m.status} />
                </td>
                <td>{m.sage_doc_ref ?? "—"}</td>
                <td style={{ color: "var(--danger)" }}>{m.error_message ?? "—"}</td>
                <td>{new Date(m.created_at).toLocaleString("fr-FR")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
