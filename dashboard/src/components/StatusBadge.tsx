interface StatusMeta {
  label: string;
  cls: string;
  icon: string;
}

const STATUS_MAP: Record<string, StatusMeta> = {
  // Documents
  draft: { label: "Brouillon", cls: "badge-neutral", icon: "•" },
  processing: { label: "Analyse OCR…", cls: "badge-info", icon: "↻" },
  needs_correction: { label: "À vérifier", cls: "badge-warn", icon: "!" },
  verified: { label: "Vérifié", cls: "badge-ok", icon: "✓" },
  batched: { label: "En lot", cls: "badge-info", icon: "◫" },
  awaiting_manager: { label: "En attente Chef", cls: "badge-info", icon: "⏳" },
  preparing_in_sage: { label: "Préparation Sage…", cls: "badge-info", icon: "↻" },
  prepared_in_sage: { label: "Brouillon Sage prêt", cls: "badge-ok", icon: "📄" },
  registered_in_sage: { label: "Enregistré Sage", cls: "badge-ok", icon: "✔" },
  rejected: { label: "Rejeté", cls: "badge-danger", icon: "✕" },
  failed: { label: "Échec", cls: "badge-danger", icon: "⚠" },

  // Batches
  open: { label: "Lot ouvert", cls: "badge-info", icon: "○" },
  in_review: { label: "À valider Chef", cls: "badge-warn", icon: "⏳" },
  approved_for_sage: { label: "Approuvé Sage", cls: "badge-ok", icon: "✓" },
  preparing: { label: "Préparation…", cls: "badge-info", icon: "↻" },
  prepared: { label: "Brouillons prêts", cls: "badge-ok", icon: "📄" },
  completed: { label: "Lot clôturé", cls: "badge-ok", icon: "✔" },
  partial_failure: { label: "Reprise requise", cls: "badge-danger", icon: "⚠" },

  // Sage session & movements
  active: { label: "Session active", cls: "badge-ok", icon: "●" },
  locked: { label: "Non connectée", cls: "badge-danger", icon: "○" },
  prepared_draft: { label: "Brouillon créé", cls: "badge-ok", icon: "✓" },
  already_exists: { label: "Déjà présent", cls: "badge-info", icon: "≡" },
  registered_by_manager: { label: "Enregistré Chef", cls: "badge-ok", icon: "✔" },
  uncertain_needs_check: { label: "État incertain", cls: "badge-warn", icon: "?" },

  // OCR line matching
  exact: { label: "Code exact", cls: "badge-ok", icon: "✓" },
  manual: { label: "Saisi / validé", cls: "badge-ok", icon: "✓" },
  normalized: { label: "Code normalisé", cls: "badge-warn", icon: "~" },
  fuzzy: { label: "Suggestion OCR", cls: "badge-warn", icon: "~" },
  unmatched: { label: "Non reconnu", cls: "badge-danger", icon: "!" },
};

export function StatusBadge({ status }: { status: string }) {
  const meta = STATUS_MAP[status] ?? {
    label: status,
    cls: "badge-neutral",
    icon: "•",
  };
  return (
    <span className={`badge ${meta.cls}`} title={`Statut technique : ${status}`}>
      <span aria-hidden="true">{meta.icon}</span>
      <span>{meta.label}</span>
    </span>
  );
}
