export type UserRole = "worker" | "manager" | "admin";

export interface UserProfile {
  id: string;
  username: string;
  full_name: string;
  role_name: UserRole;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
}

export interface Article {
  id: string;
  code: string;
  normalized_code: string;
  designation: string;
  unit: string;
  movement_family: string | null;
  is_active: boolean;
  source_version: string | null;
}

export interface Section {
  id: number;
  code: string;
  name: string;
  sage_section_code: string | null;
  is_active: boolean;
}

export interface DocumentLine {
  id: string;
  document_id: string;
  line_index: number;
  raw_ocr_code: string | null;
  raw_ocr_designation: string | null;
  raw_ocr_qty: string | null;
  article_id: string | null;
  entered_article_code: string | null;
  quantity: string | null;
  quantity_requested: string | null;
  unit: string | null;
  lot_number: string | null;
  match_type: string;
  ocr_confidence: number | null;
  match_score: number | null;
  needs_review: boolean;
  is_confirmed: boolean;
}

export interface CorrectionHistory {
  id: string;
  document_id: string;
  document_line_id: string | null;
  field_name: string;
  old_value: string | null;
  new_value: string | null;
  reason: string | null;
  corrected_by: string;
  corrected_at: string;
}

export interface ApprovalRecord {
  id: string;
  batch_id: string | null;
  document_id: string | null;
  decision: string;
  comment: string | null;
  decided_by: string;
  decided_at: string;
}

export interface OcrResultRecord {
  id: string;
  engine_name: string;
  engine_version: string;
  processing_ms: number | null;
  status: string;
  error_message: string | null;
  created_at: string;
}

export interface DuplicateWarning {
  existing_document_id: string;
  existing_document_number: string;
  existing_status: string;
  reason: string;
}

export interface DocumentSummary {
  id: string;
  document_number: string;
  paper_bon_number: string | null;
  section_id: number | null;
  bon_date: string | null;
  has_signature: boolean | null;
  status: string;
  submitted_by: string;
  verified_by: string | null;
  verified_at: string | null;
  sage_doc_ref: string | null;
  line_count: number;
  needs_review_count: number;
  latest_return_comment: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentDetail {
  id: string;
  document_number: string;
  paper_bon_number: string | null;
  client_idempotency_key: string;
  image_sha256: string;
  section_id: number | null;
  bon_date: string | null;
  has_signature: boolean | null;
  status: string;
  submitted_by: string;
  verified_by: string | null;
  verified_at: string | null;
  sage_doc_ref: string | null;
  version: number;
  lines: DocumentLine[];
  attachments: Array<{
    id: string;
    kind: string;
    mime_type: string;
    byte_size: number;
    sha256: string;
  }>;
  corrections: CorrectionHistory[];
  approvals: ApprovalRecord[];
  latest_return_comment: string | null;
  ocr_results: OcrResultRecord[];
  duplicate_warnings: DuplicateWarning[];
  created_at: string;
  updated_at: string;
}

export interface Batch {
  id: string;
  batch_code: string;
  title: string;
  status: string;
  target_count: number;
  document_count: number;
  registered_count: number;
  created_by: string;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface BatchDetail {
  batch: Batch;
  counts: {
    total: number;
    batched: number;
    awaiting_manager: number;
    preparing_in_sage: number;
    prepared_in_sage: number;
    registered_in_sage: number;
    needs_correction: number;
    rejected: number;
    failed: number;
  };
  contributor_usernames: string[];
  duplicate_warnings: string[];
  documents: DocumentSummary[];
}

export interface SageSessionStatus {
  environment: "test" | "prod" | "mock";
  is_authenticated: boolean;
  ui_map_verified: boolean;
  current_url: string | null;
  message: string;
}

export interface SageMovement {
  id: string;
  document_id: string;
  batch_id: string | null;
  idempotency_key: string;
  attempt_number: number;
  status: string;
  sage_doc_ref: string | null;
  error_code: string | null;
  error_message: string | null;
  execution_log: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface CatalogueImportSummary {
  filename: string;
  source_version: string;
  total_rows: number;
  created_count: number;
  updated_count: number;
  skipped_count: number;
  errors: Array<{ row_number: number; reason: string }>;
}

export interface SageBatchReportItem {
  document_id: string;
  document_number: string;
  paper_bon_number: string | null;
  status: string;
  line_count: number;
  sage_doc_ref: string | null;
  attempt_count: number;
  last_error: string | null;
}

export interface SageBatchReport {
  batch_id: string;
  batch_code: string;
  batch_status: string;
  total_documents: number;
  awaiting_manager: number;
  prepared_in_sage: number;
  registered_in_sage: number;
  failed: number;
  rejected: number;
  can_resume: boolean;
  items: SageBatchReportItem[];
}

export interface AuditLogEntry {
  id: number;
  actor_user_id: string | null;
  actor_type: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}
