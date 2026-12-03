import { useEffect, useState, type ChangeEvent } from "react";
import { apiClient } from "../api/client";
import type { Article, CatalogueImportSummary } from "../types/api";

export function CataloguePage({ token }: { token: string }) {
  const [query, setQuery] = useState("");
  const [articles, setArticles] = useState<Article[]>([]);
  const [summary, setSummary] = useState<CatalogueImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadArticles = async (q: string) => {
    try {
      setArticles(await apiClient.searchArticles(token, q));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur catalogue");
    }
  };

  useEffect(() => {
    void loadArticles(query);
  }, [token, query]);

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    try {
      const res = await apiClient.importCatalogue(token, file);
      setSummary(res);
      await loadArticles(query);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erreur d'import");
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card" style={{ display: "flex", justifyContent: "space-between", gap: 14, flexWrap: "wrap" }}>
        <input
          placeholder="Rechercher par code ou désignation..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{ flex: 1, minWidth: 240, padding: "8px 12px", borderRadius: 7, border: "1px solid var(--border)" }}
        />
        <label className="btn btn-primary">
          Importer Excel / CSV
          <input type="file" accept=".xlsx,.xlsm,.csv" hidden onChange={handleFileChange} />
        </label>
      </div>

      {error && <div className="alert-banner alert-danger">{error}</div>}
      {summary && (
        <div className="alert-banner badge-ok">
          Import {summary.filename}: {summary.created_count} créés, {summary.updated_count} mis à
          jour, {summary.skipped_count} ignorés.
        </div>
      )}

      <div className="card">
        <table className="table">
          <thead>
            <tr>
              <th>Code</th>
              <th>Désignation</th>
              <th>Unité</th>
              <th>Famille</th>
            </tr>
          </thead>
          <tbody>
            {articles.map((a) => (
              <tr key={a.id}>
                <td>
                  <strong>{a.code}</strong>
                </td>
                <td>{a.designation}</td>
                <td>{a.unit}</td>
                <td>{a.movement_family ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
