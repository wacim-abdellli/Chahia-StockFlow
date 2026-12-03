import { useEffect, useMemo, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Contrast,
  Maximize2,
  Plus,
  RotateCw,
  Trash2,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { apiClient } from "../api/client";
import { ConfirmModal } from "../components/ConfirmModal";
import { StatusBadge } from "../components/StatusBadge";
import type { Article, DocumentDetail, DocumentLine, DocumentSummary, Section } from "../types/api";
import { formatDateTimeFr, normalizeDecimalInput } from "../utils/format";

interface DocumentReviewProps {
  token: string;
  documents: DocumentSummary[];
  sections: Section[];
  selectedDocumentId: string | null;
  statusFilter: string;
  onStatusFilterChange: (status: string) => void;
  onSelectDocument: (id: string) => void;
  onRefresh: () => Promise<void>;
  onToast: (kind: "success" | "error" | "info", msg: string) => void;
}

const EDITABLE_STATUSES = new Set(["draft", "needs_correction", "verified", "failed"]);

export function DocumentReviewPage({
  token,
  documents,
  sections,
  selectedDocumentId,
  statusFilter,
  onStatusFilterChange,
  onSelectDocument,
  onRefresh,
  onToast,
}: DocumentReviewProps) {
  const [search, setSearch] = useState("");
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [imageKind, setImageKind] = useState<"original" | "preprocessed">("original");
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [loadingImage, setLoadingImage] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [highContrast, setHighContrast] = useState(false);
  const [fullscreenImage, setFullscreenImage] = useState(false);

  const [rejectComment, setRejectComment] = useState("");
  const [confirmDecision, setConfirmDecision] = useState<null | { returnForCorrection: boolean }>(
    null
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Header edit draft
  const [paperBon, setPaperBon] = useState("");
  const [bonDate, setBonDate] = useState("");
  const [sectionId, setSectionId] = useState<string>("");
  const [hasSignature, setHasSignature] = useState(false);

  // Line editor modal
  const [editingLine, setEditingLine] = useState<null | { existing?: DocumentLine }>(null);
  const [lineCode, setLineCode] = useState("");
  const [lineQty, setLineQty] = useState("1");
  const [lineUnit, setLineUnit] = useState("");
  const [lineLot, setLineLot] = useState("");
  const [articleQuery, setArticleQuery] = useState("");
  const [articleHits, setArticleHits] = useState<Article[]>([]);

  const filteredDocs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return documents.filter((d) => {
      if (statusFilter && d.status !== statusFilter) return false;
      if (!q) return true;
      return (
        d.document_number.toLowerCase().includes(q) ||
        (d.paper_bon_number ?? "").toLowerCase().includes(q)
      );
    });
  }, [documents, statusFilter, search]);

  const activeId = useMemo(() => {
    if (selectedDocumentId && documents.some((d) => d.id === selectedDocumentId)) {
      return selectedDocumentId;
    }
    return filteredDocs[0]?.id ?? documents[0]?.id ?? null;
  }, [selectedDocumentId, filteredDocs, documents]);

  const activeIdx = filteredDocs.findIndex((d) => d.id === activeId);

  useEffect(() => {
    setError(null);
    setRejectComment("");
    setConfirmDecision(null);
    setZoom(1);
    setRotation(0);
  }, [activeId]);

  useEffect(() => {
    if (!activeId) {
      setDetail(null);
      return;
    }
    const ctrl = new AbortController();
    setLoadingDetail(true);
    apiClient
      .getDocument(token, activeId, ctrl.signal)
      .then((loaded) => {
        setDetail(loaded);
        setPaperBon(loaded.paper_bon_number ?? "");
        setBonDate(loaded.bon_date ?? "");
        setSectionId(loaded.section_id ? String(loaded.section_id) : "");
        setHasSignature(Boolean(loaded.has_signature));
      })
      .catch((e) => {
        if (ctrl.signal.aborted) return;
        setError(e instanceof Error ? e.message : "Erreur de chargement du document");
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingDetail(false);
      });
    return () => ctrl.abort();
  }, [token, activeId, documents]);

  useEffect(() => {
    if (!activeId) {
      setImageUrl(null);
      return;
    }
    const ctrl = new AbortController();
    let createdUrl: string | null = null;
    setLoadingImage(true);
    setImageUrl(null);
    apiClient
      .fetchDocumentImageBlobUrl(token, activeId, imageKind, ctrl.signal)
      .then((url) => {
        if (ctrl.signal.aborted) {
          URL.revokeObjectURL(url);
          return;
        }
        createdUrl = url;
        setImageUrl(url);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setImageUrl(null);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingImage(false);
      });
    return () => {
      ctrl.abort();
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [token, activeId, imageKind]);

  // Keyboard shortcuts for high-volume review
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT")
      ) {
        return;
      }
      if (editingLine || confirmDecision || fullscreenImage) return;
      if (e.key === "ArrowLeft" && activeIdx > 0) {
        onSelectDocument(filteredDocs[activeIdx - 1].id);
      } else if (e.key === "ArrowRight" && activeIdx >= 0 && activeIdx < filteredDocs.length - 1) {
        onSelectDocument(filteredDocs[activeIdx + 1].id);
      } else if (e.key === "+" || e.key === "=") {
        setZoom((z) => Math.min(3, +(z + 0.25).toFixed(2)));
      } else if (e.key === "-") {
        setZoom((z) => Math.max(0.5, +(z - 0.25).toFixed(2)));
      } else if (e.key.toLowerCase() === "r") {
        setRotation((rot) => (rot + 90) % 360);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeIdx, filteredDocs, editingLine, confirmDecision, fullscreenImage, onSelectDocument]);

  useEffect(() => {
    if (!editingLine) return;
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      apiClient
        .searchArticles(token, articleQuery, false, 10, ctrl.signal)
        .then(setArticleHits)
        .catch(() => {});
    }, 220);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [token, editingLine, articleQuery]);

  const canEdit = detail ? EDITABLE_STATUSES.has(detail.status) : false;

  const handleSaveHeader = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.updateDocumentHeader(token, detail.id, {
        paper_bon_number: paperBon.trim() || null,
        section_id: sectionId ? Number(sectionId) : null,
        bon_date: bonDate || null,
        has_signature: hasSignature,
        reason: "Correction en-tête Chef de Dépôt",
      });
      setDetail(updated);
      onToast("success", "En-tête enregistré.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur de mise à jour");
    } finally {
      setBusy(false);
    }
  };

  const openLineModal = (existing?: DocumentLine) => {
    setEditingLine({ existing });
    setLineCode(existing?.entered_article_code ?? existing?.raw_ocr_code ?? "");
    setLineQty(existing?.quantity ?? existing?.raw_ocr_qty ?? "1");
    setLineUnit(existing?.unit ?? "");
    setLineLot(existing?.lot_number ?? "");
    setArticleQuery(existing?.entered_article_code ?? existing?.raw_ocr_code ?? "");
  };

  const handleSaveLine = async () => {
    if (!detail || !editingLine) return;
    const normQty = normalizeDecimalInput(lineQty);
    if (!lineCode.trim() || !normQty || Number(normQty) <= 0) {
      setError("Code article et quantité positive obligatoires.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = editingLine.existing
        ? await apiClient.updateDocumentLine(token, detail.id, editingLine.existing.id, {
            article_code: lineCode.trim(),
            quantity: normQty,
            unit: lineUnit.trim() || null,
            lot_number: lineLot.trim() || null,
            reason: "Correction ligne Chef de Dépôt",
          })
        : await apiClient.addDocumentLine(token, detail.id, {
            article_code: lineCode.trim(),
            quantity: normQty,
            unit: lineUnit.trim() || null,
            lot_number: lineLot.trim() || null,
          });
      setDetail(updated);
      setEditingLine(null);
      onToast("success", editingLine.existing ? "Ligne corrigée." : "Ligne ajoutée.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur sauvegarde ligne");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteLine = async (lineId: string) => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.deleteDocumentLine(token, detail.id, lineId);
      setDetail(updated);
      onToast("info", "Ligne supprimée.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Suppression impossible");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmBon = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.confirmDocument(token, detail.id);
      setDetail(updated);
      onToast("success", `Bon ${updated.document_number} confirmé (Vérifié).`);
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Confirmation refusée");
    } finally {
      setBusy(false);
    }
  };

  const handleReprocess = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.reprocessDocument(token, detail.id);
      setDetail(updated);
      onToast("success", "OCR relancé sur l'image originale.");
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Échec de relance OCR");
    } finally {
      setBusy(false);
    }
  };

  const executeDecision = async () => {
    if (!detail || !confirmDecision) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient.rejectDocument(
        token,
        detail.id,
        confirmDecision.returnForCorrection,
        rejectComment.trim()
      );
      setRejectComment("");
      setConfirmDecision(null);
      onToast(
        "info",
        confirmDecision.returnForCorrection
          ? "Bon renvoyé au magasinier pour correction."
          : "Bon rejeté définitivement."
      );
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action refusée");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div
        className="card"
        style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}
      >
        <input
          type="text"
          placeholder="Filtrer par N° Bon ou N° papier…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ minWidth: 210 }}
        />
        <select
          aria-label="Filtrer par statut"
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value)}
        >
          <option value="">Tous les statuts ({documents.length})</option>
          <option value="needs_correction">À vérifier</option>
          <option value="verified">Vérifiés</option>
          <option value="batched">En lot</option>
          <option value="awaiting_manager">En attente Chef</option>
          <option value="prepared_in_sage">Brouillon Sage prêt</option>
          <option value="registered_in_sage">Enregistrés Sage</option>
          <option value="failed">Échecs</option>
          <option value="rejected">Rejetés</option>
        </select>
        <select
          aria-label="Sélectionner un document"
          value={activeId ?? ""}
          onChange={(e) => onSelectDocument(e.target.value)}
          style={{ flex: 1, minWidth: 220 }}
        >
          {filteredDocs.map((d) => (
            <option key={d.id} value={d.id}>
              {d.document_number}
              {d.paper_bon_number ? ` (Papier: ${d.paper_bon_number})` : ""} — {d.status}
            </option>
          ))}
        </select>

        <button
          className="btn btn-sm"
          disabled={activeIdx <= 0}
          onClick={() => onSelectDocument(filteredDocs[activeIdx - 1].id)}
          title="Bon précédent (←)"
        >
          <ChevronLeft size={16} />
        </button>
        <button
          className="btn btn-sm"
          disabled={activeIdx < 0 || activeIdx >= filteredDocs.length - 1}
          onClick={() => onSelectDocument(filteredDocs[activeIdx + 1].id)}
          title="Bon suivant (→)"
        >
          <ChevronRight size={16} />
        </button>
        {detail && <StatusBadge status={detail.status} />}
        {detail && (detail.status === "needs_correction" || detail.status === "failed") && (
          <button className="btn btn-sm" disabled={busy} onClick={handleReprocess}>
            Relancer OCR
          </button>
        )}
      </div>

      {error && (
        <div className="alert-banner alert-danger" role="alert">
          <span>{error}</span>
          <button className="btn btn-sm" onClick={() => setError(null)}>
            Fermer
          </button>
        </div>
      )}

      {loadingDetail && !detail ? (
        <div className="card">Chargement du Bon de sortie…</div>
      ) : !detail ? (
        <div className="card" style={{ color: "var(--muted)" }}>
          Aucun document correspondant au filtre actuel.
        </div>
      ) : (
        <div className="split-review">
          <div className="card">
            <div className="topbar" style={{ marginBottom: 10 }}>
              <strong>Image du Bon papier</strong>
              <div className="topbar-actions">
                <button
                  className={`btn btn-sm ${imageKind === "original" ? "btn-primary" : ""}`}
                  onClick={() => setImageKind("original")}
                >
                  Originale
                </button>
                <button
                  className={`btn btn-sm ${imageKind === "preprocessed" ? "btn-primary" : ""}`}
                  onClick={() => setImageKind("preprocessed")}
                >
                  Prétraitée
                </button>
                <button
                  className="btn btn-sm"
                  title="Zoom arrière (-)"
                  onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.25).toFixed(2)))}
                >
                  <ZoomOut size={15} />
                </button>
                <button
                  className="btn btn-sm"
                  title="Zoom avant (+)"
                  onClick={() => setZoom((z) => Math.min(3, +(z + 0.25).toFixed(2)))}
                >
                  <ZoomIn size={15} />
                </button>
                <button
                  className="btn btn-sm"
                  title="Pivoter 90° (R)"
                  onClick={() => setRotation((r) => (r + 90) % 360)}
                >
                  <RotateCw size={15} />
                </button>
                <button
                  className={`btn btn-sm ${highContrast ? "btn-accent" : ""}`}
                  title="Contraste élevé"
                  onClick={() => setHighContrast((c) => !c)}
                >
                  <Contrast size={15} />
                </button>
                <button
                  className="btn btn-sm"
                  title="Plein écran"
                  onClick={() => setFullscreenImage(true)}
                  disabled={!imageUrl}
                >
                  <Maximize2 size={15} />
                </button>
              </div>
            </div>
            <div className="viewer-stage">
              {loadingImage ? (
                <span style={{ color: "#cbd5e1" }}>Chargement de l&apos;image…</span>
              ) : imageUrl ? (
                <img
                  src={imageUrl}
                  alt={detail.document_number}
                  style={{
                    transform: `scale(${zoom}) rotate(${rotation}deg)`,
                    filter: highContrast ? "contrast(1.45) brightness(1.06)" : undefined,
                  }}
                />
              ) : (
                <span style={{ color: "#94a3b8" }}>Image indisponible.</span>
              )}
            </div>
            <div style={{ marginTop: 8, fontSize: "0.78rem", color: "var(--muted)" }}>
              Raccourcis clavier : ← / → changer de Bon • + / - zoom • R pivoter
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="card">
              <div className="topbar" style={{ marginBottom: 10 }}>
                <h3 style={{ margin: 0 }}>En-tête &amp; Traçabilité</h3>
                <span className="mono" style={{ fontSize: "0.82rem", color: "var(--muted)" }}>
                  v{detail.version} • {formatDateTimeFr(detail.created_at)}
                </span>
              </div>

              {detail.latest_return_comment && (
                <div className="alert-banner alert-danger">
                  <span>Motif précédent : {detail.latest_return_comment}</span>
                </div>
              )}

              {detail.duplicate_warnings.map((w, idx) => (
                <div
                  key={`${w.existing_document_id}-${idx}`}
                  className="alert-banner alert-warn"
                >
                  <span>
                    Doublon avec <strong className="mono">{w.existing_document_number}</strong> (
                    {w.existing_status}) — {w.reason}
                  </span>
                  <button
                    className="btn btn-sm"
                    onClick={() => onSelectDocument(w.existing_document_id)}
                  >
                    Voir l&apos;original
                  </button>
                </div>
              ))}

              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
                  gap: 10,
                }}
              >
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>N° Interne</label>
                  <input value={detail.document_number} disabled className="mono" />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label htmlFor="hdr-paper">N° Bon Papier</label>
                  <input
                    id="hdr-paper"
                    value={paperBon}
                    disabled={!canEdit || busy}
                    onChange={(e) => setPaperBon(e.target.value)}
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label htmlFor="hdr-section">Département / Section</label>
                  <select
                    id="hdr-section"
                    value={sectionId}
                    disabled={!canEdit || busy}
                    onChange={(e) => setSectionId(e.target.value)}
                  >
                    <option value="">— Non renseigné —</option>
                    {sections.map((s) => (
                      <option key={s.id} value={String(s.id)}>
                        {s.code} — {s.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label htmlFor="hdr-date">Date Bon</label>
                  <input
                    id="hdr-date"
                    type="date"
                    value={bonDate}
                    disabled={!canEdit || busy}
                    onChange={(e) => setBonDate(e.target.value)}
                  />
                </div>
              </div>

              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: 10,
                  marginTop: 12,
                }}
              >
                <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.9rem" }}>
                  <input
                    type="checkbox"
                    checked={hasSignature}
                    disabled={!canEdit || busy}
                    onChange={(e) => setHasSignature(e.target.checked)}
                  />
                  <span>Signature présente sur le Bon papier</span>
                </label>

                <div style={{ display: "flex", gap: 8 }}>
                  {detail.sage_doc_ref && (
                    <span className="badge badge-ok mono">Sage : {detail.sage_doc_ref}</span>
                  )}
                  {canEdit && (
                    <button
                      className="btn btn-sm btn-primary"
                      disabled={busy}
                      onClick={handleSaveHeader}
                    >
                      Enregistrer en-tête
                    </button>
                  )}
                </div>
              </div>
            </div>

            <div className="card">
              <div className="topbar" style={{ marginBottom: 10 }}>
                <h3 style={{ margin: 0 }}>Lignes d&apos;articles ({detail.lines.length})</h3>
                <div style={{ display: "flex", gap: 8 }}>
                  {canEdit && (
                    <button
                      className="btn btn-sm"
                      disabled={busy}
                      onClick={() => openLineModal()}
                    >
                      <Plus size={15} /> Ajouter ligne
                    </button>
                  )}
                  {canEdit && detail.status !== "verified" && (
                    <button
                      className="btn btn-sm btn-primary"
                      disabled={busy}
                      onClick={handleConfirmBon}
                    >
                      Confirmer ce Bon
                    </button>
                  )}
                </div>
              </div>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Code</th>
                      <th>OCR Brut / Désignation</th>
                      <th>Qté Servie</th>
                      <th>Qté Dem.</th>
                      <th>N° Lot</th>
                      <th>Confiance</th>
                      <th>État</th>
                      {canEdit && <th>Actions</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {detail.lines.map((line) => (
                      <tr key={line.id}>
                        <td>{line.line_index}</td>
                        <td className="mono">
                          <strong>{line.entered_article_code ?? "—"}</strong>
                        </td>
                        <td style={{ color: "var(--muted)", maxWidth: 200 }}>
                          <span className="mono">{line.raw_ocr_code ?? "—"}</span>
                          {line.raw_ocr_designation ? ` • ${line.raw_ocr_designation}` : ""}
                        </td>
                        <td className="tabular">
                          <strong>
                            {line.quantity ?? "—"} {line.unit ?? ""}
                          </strong>
                        </td>
                        <td className="tabular">{line.quantity_requested ?? "—"}</td>
                        <td className="mono">{line.lot_number ?? "—"}</td>
                        <td className="tabular">
                          {line.ocr_confidence !== null
                            ? `${Math.round(line.ocr_confidence * 100)}%`
                            : "—"}
                        </td>
                        <td>
                          <StatusBadge
                            status={line.is_confirmed ? "verified" : line.match_type}
                          />
                        </td>
                        {canEdit && (
                          <td>
                            <div style={{ display: "flex", gap: 4 }}>
                              <button
                                className="btn btn-sm"
                                disabled={busy}
                                onClick={() => openLineModal(line)}
                              >
                                Éditer
                              </button>
                              <button
                                className="btn btn-sm"
                                title="Supprimer ligne"
                                disabled={busy}
                                onClick={() => handleDeleteLine(line.id)}
                              >
                                <Trash2 size={14} color="#b91c1c" />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    ))}
                    {detail.lines.length === 0 && (
                      <tr>
                        <td colSpan={canEdit ? 9 : 8} style={{ color: "var(--muted)" }}>
                          Aucune ligne extraite.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>
                Historique des corrections ({detail.corrections.length})
              </h3>
              {detail.corrections.length === 0 ? (
                <p style={{ color: "var(--muted)", margin: 0 }}>Aucune correction manuelle.</p>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Champ</th>
                        <th>Avant</th>
                        <th>Après</th>
                        <th>Motif</th>
                        <th>Date</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.corrections.map((c) => (
                        <tr key={c.id}>
                          <td>{c.field_name}</td>
                          <td>{c.old_value ?? "—"}</td>
                          <td>{c.new_value ?? "—"}</td>
                          <td>{c.reason ?? "—"}</td>
                          <td>{formatDateTimeFr(c.corrected_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {detail.status === "awaiting_manager" && (
              <div className="card">
                <h3 style={{ marginTop: 0 }}>Décision Chef de Dépôt</h3>
                <div className="field">
                  <label htmlFor="reject-comment">Motif (obligatoire, min. 3 caractères)</label>
                  <textarea
                    id="reject-comment"
                    rows={2}
                    value={rejectComment}
                    onChange={(e) => setRejectComment(e.target.value)}
                    placeholder="Ex: Code article illisible ou signature manquante"
                  />
                </div>
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <button
                    className="btn"
                    disabled={busy || rejectComment.trim().length < 3}
                    onClick={() => setConfirmDecision({ returnForCorrection: true })}
                  >
                    Renvoyer au magasinier
                  </button>
                  <button
                    className="btn btn-danger"
                    disabled={busy || rejectComment.trim().length < 3}
                    onClick={() => setConfirmDecision({ returnForCorrection: false })}
                  >
                    Rejeter définitivement
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {editingLine && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3 style={{ marginTop: 0 }}>
              {editingLine.existing
                ? `Corriger ligne #${editingLine.existing.line_index}`
                : "Ajouter un article"}
            </h3>
            <div className="field">
              <label>Rechercher au catalogue</label>
              <input
                value={articleQuery}
                onChange={(e) => setArticleQuery(e.target.value)}
                placeholder="Code ou désignation…"
              />
            </div>
            {articleHits.length > 0 && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 12 }}>
                {articleHits.slice(0, 6).map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setLineCode(a.code);
                      setLineUnit(a.unit);
                    }}
                  >
                    <span className="mono">{a.code}</span> — {a.designation} ({a.unit})
                  </button>
                ))}
              </div>
            )}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="field">
                <label>Code article *</label>
                <input value={lineCode} onChange={(e) => setLineCode(e.target.value)} />
              </div>
              <div className="field">
                <label>Quantité servie *</label>
                <input value={lineQty} onChange={(e) => setLineQty(e.target.value)} />
              </div>
              <div className="field">
                <label>Unité</label>
                <input value={lineUnit} onChange={(e) => setLineUnit(e.target.value)} />
              </div>
              <div className="field">
                <label>N° de lot</label>
                <input value={lineLot} onChange={(e) => setLineLot(e.target.value)} />
              </div>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
              <button className="btn" onClick={() => setEditingLine(null)} disabled={busy}>
                Annuler
              </button>
              <button className="btn btn-primary" onClick={handleSaveLine} disabled={busy}>
                Enregistrer
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmModal
        open={confirmDecision !== null}
        title={
          confirmDecision?.returnForCorrection
            ? "Renvoyer ce Bon au magasinier ?"
            : "Rejeter définitivement ce Bon ?"
        }
        description={
          confirmDecision?.returnForCorrection
            ? `Le Bon ${detail?.document_number ?? ""} sera retiré du lot et renvoyé au magasinier avec le motif : « ${rejectComment.trim()} ».`
            : `Attention : le rejet de ${detail?.document_number ?? ""} est irréversible. Motif : « ${rejectComment.trim()} ».`
        }
        confirmLabel={confirmDecision?.returnForCorrection ? "Renvoyer" : "Rejeter"}
        confirmVariant={confirmDecision?.returnForCorrection ? "primary" : "danger"}
        busy={busy}
        onCancel={() => setConfirmDecision(null)}
        onConfirm={() => void executeDecision()}
      />

      {fullscreenImage && imageUrl && (
        <div
          className="modal-backdrop"
          style={{ background: "rgba(0,0,0,0.88)" }}
          onClick={() => setFullscreenImage(false)}
        >
          <img
            src={imageUrl}
            alt={detail?.document_number}
            style={{
              maxWidth: "95vw",
              maxHeight: "92vh",
              transform: `rotate(${rotation}deg)`,
            }}
          />
        </div>
      )}
    </div>
  );
}
