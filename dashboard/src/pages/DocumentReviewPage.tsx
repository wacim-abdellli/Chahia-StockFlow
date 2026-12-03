import { useEffect, useState } from "react";
import { apiClient } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import type { DocumentDetail, DocumentSummary, Section } from "../types/api";

interface DocumentReviewProps {
  token: string;
  documents: DocumentSummary[];
  sections: Section[];
  selectedDocumentId: string | null;
  onSelectDocument: (id: string) => void;
  onRefresh: () => void;
}

export function DocumentReviewPage({
  token,
  documents,
  sections,
  selectedDocumentId,
  onSelectDocument,
  onRefresh,
}: DocumentReviewProps) {
  const activeId = selectedDocumentId ?? documents[0]?.id ?? null;
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [imageKind, setImageKind] = useState<"original" | "preprocessed">("original");
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [rejectComment, setRejectComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    if (!activeId) {
      setDetail(null);
      return;
    }
    setError(null);
    apiClient
      .getDocument(token, activeId)
      .then(setDetail)
      .catch((e) => setError(e instanceof Error ? e.message : "Erreur de chargement"));
  }, [token, activeId, documents]);

  useEffect(() => {
    if (!activeId) return;
    let objectUrl: string | null = null;
    apiClient
      .fetchDocumentImageBlobUrl(token, activeId, imageKind)
      .then((url) => {
        objectUrl = url;
        setImageUrl(url);
      })
      .catch(() => setImageUrl(null));
    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [token, activeId, imageKind]);

  const sectionName = (secId: number | null) =>
    sections.find((s) => s.id === secId)?.name ?? "Non renseigné";

  const handleReject = async (returnForCorrection: boolean) => {
    if (!detail || rejectComment.trim().length < 3) {
      setError("Veuillez saisir un motif d'au moins 3 caractères.");
      return;
    }
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      await apiClient.rejectDocument(token, detail.id, returnForCorrection, rejectComment.trim());
      setRejectComment("");
      setFeedback(
        returnForCorrection
          ? "Bon renvoyé au magasinier pour correction."
          : "Bon rejeté définitivement."
      );
      const refreshed = await apiClient.getDocument(token, detail.id);
      setDetail(refreshed);
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action refusée");
    } finally {
      setBusy(false);
    }
  };

  const handleReprocess = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await apiClient.reprocessDocument(token, detail.id);
      setDetail(updated);
      setFeedback("OCR relancé sur l'image originale.");
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Échec de relance OCR");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card" style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <label htmlFor="doc-picker">
          <strong>Document :</strong>
        </label>
        <select
          id="doc-picker"
          value={activeId ?? ""}
          onChange={(e) => onSelectDocument(e.target.value)}
          style={{ padding: "7px 10px", borderRadius: 6, border: "1px solid var(--border)" }}
        >
          {documents.map((d) => (
            <option key={d.id} value={d.id}>
              {d.document_number} ({d.status})
            </option>
          ))}
        </select>
        {detail && <StatusBadge status={detail.status} />}
        {detail && (detail.status === "needs_correction" || detail.status === "failed") && (
          <button className="btn" disabled={busy} onClick={handleReprocess}>
            Relancer OCR
          </button>
        )}
      </div>

      {error && <div className="alert-banner alert-danger">{error}</div>}
      {feedback && <div className="alert-banner badge-ok">{feedback}</div>}

      {!detail ? (
        <div className="card">Aucun document sélectionné.</div>
      ) : (
        <div className="split-review">
          <div className="card">
            <div className="topbar" style={{ marginBottom: 12 }}>
              <strong>Image du Bon papier</strong>
              <div style={{ display: "flex", gap: 6 }}>
                <button
                  className={`btn ${imageKind === "original" ? "btn-primary" : ""}`}
                  onClick={() => setImageKind("original")}
                >
                  Originale
                </button>
                <button
                  className={`btn ${imageKind === "preprocessed" ? "btn-primary" : ""}`}
                  onClick={() => setImageKind("preprocessed")}
                >
                  Prétraitée
                </button>
              </div>
            </div>
            {imageUrl ? (
              <img className="bon-image-frame" src={imageUrl} alt={detail.document_number} />
            ) : (
              <p style={{ color: "var(--muted)" }}>Image indisponible.</p>
            )}
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="card">
              <h3 style={{ marginTop: 0 }}>En-tête & Traçabilité</h3>
              {detail.duplicate_warnings.map((w) => (
                <div key={w.existing_document_id} className="alert-banner alert-warn">
                  Doublon détecté avec {w.existing_document_number} ({w.existing_status})
                </div>
              ))}
              <p>
                <strong>N° Interne :</strong> {detail.document_number} <br />
                <strong>N° Papier :</strong> {detail.paper_bon_number ?? "—"} <br />
                <strong>Département :</strong> {sectionName(detail.section_id)} <br />
                <strong>Date Bon :</strong> {detail.bon_date ?? "—"} <br />
                <strong>Référence Sage :</strong> {detail.sage_doc_ref ?? "—"}
              </p>
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>Lignes d&apos;articles extraites</h3>
              <table className="table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Code</th>
                    <th>OCR Brut</th>
                    <th>Quantité</th>
                    <th>Confiance</th>
                    <th>État</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.lines.map((line) => (
                    <tr key={line.id}>
                      <td>{line.line_index}</td>
                      <td>
                        <strong>{line.entered_article_code ?? "—"}</strong>
                      </td>
                      <td style={{ color: "var(--muted)" }}>{line.raw_ocr_code ?? "—"}</td>
                      <td>
                        {line.quantity ?? "—"} {line.unit ?? ""}
                      </td>
                      <td>
                        {line.ocr_confidence !== null
                          ? `${Math.round(line.ocr_confidence * 100)}%`
                          : "—"}
                      </td>
                      <td>
                        <StatusBadge
                          status={line.is_confirmed ? "verified" : line.match_type}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>Historique des corrections ({detail.corrections.length})</h3>
              {detail.corrections.length === 0 ? (
                <p style={{ color: "var(--muted)", margin: 0 }}>Aucune correction manuelle.</p>
              ) : (
                <table className="table">
                  <thead>
                    <tr>
                      <th>Champ</th>
                      <th>Avant</th>
                      <th>Après</th>
                      <th>Motif</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.corrections.map((c) => (
                      <tr key={c.id}>
                        <td>{c.field_name}</td>
                        <td>{c.old_value ?? "—"}</td>
                        <td>{c.new_value ?? "—"}</td>
                        <td>{c.reason ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            {detail.status === "awaiting_manager" && (
              <div className="card">
                <h3 style={{ marginTop: 0 }}>Décision Chef de Dépôt</h3>
                <div className="field">
                  <label htmlFor="reject-comment">Motif (si renvoi ou rejet)</label>
                  <textarea
                    id="reject-comment"
                    rows={2}
                    value={rejectComment}
                    onChange={(e) => setRejectComment(e.target.value)}
                    placeholder="Ex: Code article illisible ou signature manquante"
                  />
                </div>
                <div style={{ display: "flex", gap: 10 }}>
                  <button
                    className="btn"
                    disabled={busy}
                    onClick={() => handleReject(true)}
                  >
                    Renvoyer pour correction
                  </button>
                  <button
                    className="btn btn-danger"
                    disabled={busy}
                    onClick={() => handleReject(false)}
                  >
                    Rejeter le Bon
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
