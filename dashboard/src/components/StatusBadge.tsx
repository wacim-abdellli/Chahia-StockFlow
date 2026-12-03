export function StatusBadge({ status }: { status: string }) {
  let cls = "badge ";
  if (
    status === "verified" ||
    status === "prepared_in_sage" ||
    status === "registered_in_sage" ||
    status === "prepared_draft" ||
    status === "already_exists" ||
    status === "registered_by_manager" ||
    status === "prepared" ||
    status === "completed" ||
    status === "approved_for_sage"
  ) {
    cls += "badge-ok";
  } else if (
    status === "needs_correction" ||
    status === "in_review" ||
    status === "awaiting_manager" ||
    status === "partial_failure" ||
    status === "uncertain_needs_check"
  ) {
    cls += "badge-warn";
  } else if (status === "failed" || status === "rejected") {
    cls += "badge-danger";
  } else {
    cls += "badge-info";
  }
  return <span className={cls}>{status}</span>;
}
