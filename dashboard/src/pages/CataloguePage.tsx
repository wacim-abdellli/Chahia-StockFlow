import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { Plus, Upload } from "lucide-react";
import { apiClient } from "../api/client";
import type { Article, CatalogueImportSummary, Section } from "../types/api";

interface CatalogueProps {
  token: string;
  sections: Section[];
  onRefresh: () => Promise<void>;
  onToast: (kind: "success" | "error" | "info", msg: string) => void;
}

export function CataloguePage({ token, sections, onRefresh, onToast }: CatalogueProps) {
  const [query, setQuery] = useState("");
  const [includeInactive, setIncludeInactive] = useState(false);
  const [articles, setArticles] = useState<Article[]>([]);
  const [summary, setSummary] = useState<CatalogueImportSummary | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Article modal state
  const [articleModal, setArticleModal] = useState<null | { existing?: Article }>(null);
  const [artCode, setArtCode] = useState("");
  const [artDes, setArtDes] = useState("");
  const [artUnit, setArtUnit] = useState("UN");
  const [artFam, setArtFam] = useState("");
  const [artActive, setArtActive] = useState(true);
  const [savingArt, setSavingArt] = useState(false);

  // Section modal state
  const [secCode, setSecCode] = useState("");
  const [secName, setSecName] = useState("");
  const [secSage, setSecSage] = useState("");
  const [savingSec, setSavingSec] = useState(false);

  const loadArticles = useCallback(
    async (q: string, showInactive: boolean, signal?: AbortSignal) => {
      setError(null);
      try {
        const res = await apiClient.searchArticles(token, q, showInactive, 80, signal);
        if (!signal?.aborted) setArticles(res);
      } catch (e) {
        if (!signal?.aborted) {
          setError(e instanceof Error ? e.message : "Erreur catalogue");
        }
      }
    },
    [token]
  );

  useEffect(() => {
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      void loadArticles(query, includeInactive, ctrl.signal);
    }, 200);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [query, includeInactive, loadArticles]);

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow re-selecting same filename after fixing errors
    if (!file) return;
    setError(null);
    setUploading(true);
    try {
      const res = await apiClient.importCatalogue(token, file);
      setSummary(res);
      onToast(
        "success",
        `Catalogue importé : ${res.created_count} créés, ${res.updated_count} mis à jour.`
      );
      await loadArticles(query, includeInactive);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur d'import");
    } finally {
      setUploading(false);
    }
  };

  const openArticleModal = (existing?: Article) => {
    setArticleModal({ existing });
    setArtCode(existing?.code ?? "");
    setArtDes(existing?.designation ?? "");
    setArtUnit(existing?.unit ?? "UN");
    setArtFam(existing?.movement_family ?? "");
    setArtActive(existing?.is_active ?? true);
  };

  const handleSaveArticle = async () => {
    if (!articleModal) return;
    setSavingArt(true);
    setError(null);
    try {
      if (articleModal.existing) {
        await apiClient.updateArticle(token, articleModal.existing.id, {
          designation: artDes.trim(),
          unit: artUnit.trim(),
          movement_family: artFam.trim() || null,
          is_active: artActive,
        });
        onToast("success", `Article ${articleModal.existing.code} mis à jour.`);
      } else {
        await apiClient.createArticle(token, {
          code: artCode.trim(),
          designation: artDes.trim(),
          unit: artUnit.trim() || "UN",
          movement_family: artFam.trim() || null,
        });
        onToast("success", `Article ${artCode.trim()} ajouté.`);
      }
      setArticleModal(null);
      await loadArticles(query, includeInactive);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur article");
    } finally {
      setSavingArt(false);
    }
  };

  const handleCreateSection = async () => {
    if (!secCode.trim() || !secName.trim()) return;
    setSavingSec(true);
    setError(null);
    try {
      await apiClient.createSection(token, {
        code: secCode.trim().toUpperCase(),
        name: secName.trim(),
        sage_section_code: secSage.trim() || null,
      });
      setSecCode("");
      setSecName("");
      setSecSage("");
      onToast("success", "Section ajoutée.");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur section");
    } finally {
      setSavingSec(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div
        className="card"
        style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}
      >
        <input
          type="text"
          aria-label="Rechercher article"
          placeholder="Rechercher par code ou désignation…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ flex: 1, minWidth: 220 }}
        />
        <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.86rem" }}>
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(e) => setIncludeInactive(e.target.checked)}
          />
          <span>Inclure inactifs</span>
        </label>
        <button className="btn" onClick={() => openArticleModal()}>
          <Plus size={15} /> Nouvel article
        </button>
        <button
          className="btn btn-primary"
          disabled={uploading}
          onClick={() => fileInputRef.current?.click()}
        >
          <Upload size={15} /> {uploading ? "Import…" : "Importer Excel / CSV"}
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".xlsx,.csv"
          hidden
          onChange={handleFileChange}
        />
      </div>

      {error && (
        <div className="alert-banner alert-danger" role="alert">
          <span>{error}</span>
        </div>
      )}

      {summary && (
        <div className="card">
          <div className="alert-banner alert-success" style={{ marginBottom: summary.errors.length ? 12 : 0 }}>
            <span>
              Import <strong>{summary.filename}</strong> ({summary.total_rows} lignes) :{" "}
              {summary.created_count} créés, {summary.updated_count} mis à jour,{" "}
              {summary.skipped_count} ignorés.
            </span>
          </div>
          {summary.errors.length > 0 && (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Ligne Excel</th>
                    <th>Motif</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.errors.slice(0, 20).map((err, i) => (
                    <tr key={`${err.row_number}-${i}`}>
                      <td className="tabular">Ligne {err.row_number}</td>
                      <td style={{ color: "var(--danger)" }}>{err.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Articles autorisés ({articles.length})</h3>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Code</th>
                <th>Désignation</th>
                <th>Unité</th>
                <th>Famille</th>
                <th>Statut</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {articles.map((a) => (
                <tr key={a.id}>
                  <td className="mono">
                    <strong>{a.code}</strong>
                  </td>
                  <td>{a.designation}</td>
                  <td>{a.unit}</td>
                  <td>{a.movement_family ?? "—"}</td>
                  <td>
                    <span className={`badge ${a.is_active ? "badge-ok" : "badge-neutral"}`}>
                      {a.is_active ? "Actif" : "Inactif"}
                    </span>
                  </td>
                  <td>
                    <button className="btn btn-sm" onClick={() => openArticleModal(a)}>
                      Modifier
                    </button>
                  </td>
                </tr>
              ))}
              {articles.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ color: "var(--muted)" }}>
                    Aucun article trouvé.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Sections / Départements Usine ({sections.length})</h3>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
          <input
            placeholder="Code (ex: ABAT)"
            value={secCode}
            onChange={(e) => setSecCode(e.target.value)}
            style={{ width: 130 }}
          />
          <input
            placeholder="Nom département"
            value={secName}
            onChange={(e) => setSecName(e.target.value)}
            style={{ flex: 1, minWidth: 180 }}
          />
          <input
            placeholder="Code section Sage (optionnel)"
            value={secSage}
            onChange={(e) => setSecSage(e.target.value)}
            style={{ width: 190 }}
          />
          <button
            className="btn btn-primary btn-sm"
            disabled={savingSec || !secCode.trim() || !secName.trim()}
            onClick={handleCreateSection}
          >
            <Plus size={14} /> Ajouter Section
          </button>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Code</th>
                <th>Département</th>
                <th>Code Sage X3</th>
              </tr>
            </thead>
            <tbody>
              {sections.map((s) => (
                <tr key={s.id}>
                  <td className="mono">
                    <strong>{s.code}</strong>
                  </td>
                  <td>{s.name}</td>
                  <td className="mono">{s.sage_section_code ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {articleModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h3 style={{ marginTop: 0 }}>
              {articleModal.existing
                ? `Modifier ${articleModal.existing.code}`
                : "Nouvel article autorisé"}
            </h3>
            {!articleModal.existing && (
              <div className="field">
                <label>Code article *</label>
                <input value={artCode} onChange={(e) => setArtCode(e.target.value)} />
              </div>
            )}
            <div className="field">
              <label>Désignation *</label>
              <input value={artDes} onChange={(e) => setArtDes(e.target.value)} />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="field">
                <label>Unité *</label>
                <input value={artUnit} onChange={(e) => setArtUnit(e.target.value)} />
              </div>
              <div className="field">
                <label>Famille mouvement</label>
                <input value={artFam} onChange={(e) => setArtFam(e.target.value)} />
              </div>
            </div>
            {articleModal.existing && (
              <label style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
                <input
                  type="checkbox"
                  checked={artActive}
                  onChange={(e) => setArtActive(e.target.checked)}
                />
                <span>Article actif</span>
              </label>
            )}
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
              <button className="btn" disabled={savingArt} onClick={() => setArticleModal(null)}>
                Annuler
              </button>
              <button className="btn btn-primary" disabled={savingArt} onClick={handleSaveArticle}>
                Enregistrer
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
