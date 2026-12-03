import { useCallback, useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import { apiClient } from "../api/client";
import type { AuditLogEntry, UserProfile, UserRole } from "../types/api";
import { formatDateTimeFr } from "../utils/format";

interface AdminPageProps {
  token: string;
  currentUser: UserProfile;
  onToast: (kind: "success" | "error" | "info", msg: string) => void;
}

export function AdminPage({ token, currentUser, onToast }: AdminPageProps) {
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [actionFilter, setActionFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("worker");

  const isAdmin = currentUser.role_name === "admin";

  const load = useCallback(async () => {
    setError(null);
    try {
      const [u, l] = await Promise.all([
        apiClient.listUsers(token),
        apiClient.listAuditLogs(token, actionFilter.trim() || undefined, 100),
      ]);
      setUsers(u);
      setLogs(l);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Erreur de chargement");
    }
  }, [token, actionFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreateUser = async () => {
    if (!username.trim() || !fullName.trim() || password.length < 8) {
      setError("Identifiant, nom complet et mot de passe (min 8 car.) obligatoires.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await apiClient.createUser(token, {
        username: username.trim(),
        full_name: fullName.trim(),
        password,
        role,
      });
      setUsername("");
      setFullName("");
      setPassword("");
      onToast("success", "Compte créé avec succès.");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Création refusée");
    } finally {
      setBusy(false);
    }
  };

  const toggleActive = async (u: UserProfile) => {
    setBusy(true);
    setError(null);
    try {
      await apiClient.updateUser(token, u.id, { is_active: !u.is_active });
      onToast(
        "info",
        `Compte ${u.username} ${!u.is_active ? "réactivé" : "désactivé"}.`
      );
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Mise à jour refusée");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {error && (
        <div className="alert-banner alert-danger" role="alert">
          <span>{error}</span>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Comptes Magasiniers &amp; Managers ({users.length})</h3>

        {isAdmin && (
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
              gap: 8,
              marginBottom: 14,
              padding: 12,
              background: "var(--surface-alt)",
              borderRadius: 8,
              border: "1px solid var(--border)",
            }}
          >
            <input
              placeholder="Identifiant (ex: worker2)"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
            <input
              placeholder="Nom complet"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
            <input
              type="password"
              placeholder="Mot de passe (8+ car.)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <select value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
              <option value="worker">Magasinier (worker)</option>
              <option value="manager">Chef de Dépôt (manager)</option>
              <option value="admin">Administrateur (admin)</option>
            </select>
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={handleCreateUser}>
              <UserPlus size={15} /> Créer compte
            </button>
          </div>
        )}

        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Identifiant</th>
                <th>Nom complet</th>
                <th>Rôle</th>
                <th>Statut</th>
                <th>Dernière connexion</th>
                {isAdmin && <th>Action</th>}
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="mono">
                    <strong>{u.username}</strong>
                  </td>
                  <td>{u.full_name}</td>
                  <td>{u.role_name}</td>
                  <td>
                    <span className={`badge ${u.is_active ? "badge-ok" : "badge-danger"}`}>
                      {u.is_active ? "Actif" : "Désactivé"}
                    </span>
                  </td>
                  <td>{formatDateTimeFr(u.last_login_at)}</td>
                  {isAdmin && (
                    <td>
                      <button
                        className="btn btn-sm"
                        disabled={busy || u.id === currentUser.id}
                        onClick={() => void toggleActive(u)}
                      >
                        {u.is_active ? "Désactiver" : "Activer"}
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="topbar" style={{ marginBottom: 10 }}>
          <h3 style={{ margin: 0 }}>Journal d&apos;audit système ({logs.length})</h3>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              placeholder="Filtrer par action (ex: sage.)"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
            />
            <button className="btn btn-sm" onClick={() => void load()}>
              Filtrer
            </button>
          </div>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Horodatage</th>
                <th>Action</th>
                <th>Rôle</th>
                <th>Entité</th>
                <th>IP</th>
                <th>Détails</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((l) => (
                <tr key={l.id}>
                  <td>{formatDateTimeFr(l.created_at)}</td>
                  <td className="mono">{l.action}</td>
                  <td>{l.actor_type}</td>
                  <td className="mono">
                    {l.entity_type}:{l.entity_id.slice(0, 8)}
                  </td>
                  <td className="mono">{l.ip_address ?? "—"}</td>
                  <td className="mono" style={{ fontSize: "0.78rem" }}>
                    {JSON.stringify(l.details)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
