export type OperationalRole =
  | "Police Officer"
  | "Forensic Investigator"
  | "Senior Investigator";

export type UserRole = OperationalRole | "Administrator";

export interface User {
  id: string;
  email: string;
  full_name: string;
  organization: string;
  badge_number: string | null;
  role: UserRole;
  is_active: boolean;
  is_verified: boolean;
  onboarding_completed: boolean;
  analytics_opt_in: boolean;
  theme_preference?: "dark" | "light";
  created_at: string;
}

export interface DirectoryUser {
  id: string;
  full_name: string;
  email: string;
  organization: string;
  role: UserRole;
}

export interface ForensicCase {
  id: string;
  case_number: string;
  title: string;
  description: string;
  status: "OPEN" | "IN_PROGRESS" | "UNDER_REVIEW" | "CLOSED";
  priority: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  incident_type: string;
  incident_location: string;
  incident_date: string | null;
  closed_reason: string | null;
  closed_at: string | null;
  closed_by_id: string | null;
  owner_id: string;
  owner_name: string | null;
  evidence_count: number;
  created_at: string;
  updated_at: string;
}

export interface CaseNote {
  id: string;
  case_id: string;
  author_id: string;
  author_name: string | null;
  note_type: "INVESTIGATION" | "HYPOTHESIS" | "CLOSURE" | "REVIEW";
  content: string;
  created_at: string;
}

export interface CaseDocument {
  id: string;
  case_id: string;
  uploaded_by_id: string;
  uploaded_by_name: string | null;
  title: string;
  doc_type: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  created_at: string;
}

export interface CaseTimelineEvent {
  timestamp: string;
  category: string;
  title: string;
  detail: string;
}

export interface EvidenceItem {
  id: string;
  evidence_code: string;
  case_id: string;
  case_number: string | null;
  parent_evidence_id: string | null;
  root_evidence_id: string | null;
  generation: number;
  title: string;
  description: string;
  evidence_type: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  encryption_alg: string;
  purpose: string;
  derivation_operation: string | null;
  storage_location: string;
  legal_hold: boolean;
  legal_hold_reason: string | null;
  retention_until: string | null;
  disposition_status: "ACTIVE" | "LEGAL_HOLD" | "ARCHIVED" | "DISPOSED";
  disposition_notes: string | null;
  archived_at: string | null;
  custody_status: string;
  current_custodian_id: string;
  current_custodian_name: string | null;
  registered_by_id: string;
  registered_by_name: string | null;
  blockchain_tx_id: string | null;
  blockchain_mode: "fabric" | "simulation";
  created_at: string;
}

export interface EvidenceLabel {
  evidence_id: string;
  evidence_code: string;
  case_number: string;
  sha256_hash: string;
  storage_location: string;
  custody_status: string;
  barcode_value: string;
  qr_payload: string;
}

export interface LineageEdge {
  id: string;
  parent_evidence_id: string;
  child_evidence_id: string;
  parent_hash: string;
  child_hash: string;
  operation: string;
  tool_name: string;
  tool_version: string;
  notes: string;
  performed_by_id: string;
  performed_by_name: string | null;
  blockchain_tx_id: string | null;
  blockchain_mode: "fabric" | "simulation";
  created_at: string;
}

export interface LineageGraph {
  root_evidence_id: string;
  nodes: EvidenceItem[];
  edges: LineageEdge[];
  missing_parent_ids?: string[];
  warnings?: string[];
}

export interface TamperSimulationResult {
  simulation_id: string;
  is_simulation: boolean;
  label: string;
  evidence_id: string;
  evidence_code: string;
  evidence_title: string;
  mutation_mode: "append_marker" | "flip_byte";
  registered_sha256: string;
  pre_check_original_sha256: string;
  simulated_modified_sha256: string;
  post_check_original_sha256: string;
  original_unchanged: boolean;
  mismatch_detected: boolean;
  integrity_verdict: string;
  blockchain_tx_id: string | null;
  blockchain_mode: "fabric" | "simulation";
  notification_created: boolean;
  performed_by_id: string;
  performed_by_name: string | null;
  created_at: string;
}

export interface CustodyEvent {
  id: string;
  evidence_id: string;
  evidence_code: string | null;
  evidence_title: string | null;
  sender_id: string;
  sender_name: string | null;
  receiver_id: string;
  receiver_name: string | null;
  location: string;
  purpose: string;
  status: "PENDING" | "ACKNOWLEDGED" | "REJECTED";
  acknowledged_at: string | null;
  acknowledgement_note: string;
  blockchain_tx_id: string | null;
  blockchain_mode: "fabric" | "simulation";
  created_at: string;
}

export interface AccessAuditLog {
  id: string;
  evidence_id: string;
  evidence_code: string | null;
  user_id: string;
  user_name: string | null;
  user_email: string | null;
  action: "VIEW" | "DOWNLOAD" | "DERIVE" | "TRANSFER" | "EXPORT";
  ip_address: string | null;
  metadata_json: Record<string, unknown>;
  blockchain_tx_id: string | null;
  blockchain_mode: "fabric" | "simulation";
  created_at: string;
}

export interface SecurityAuditLog {
  id: string;
  user_id: string | NoneOrString;
  actor_email: string;
  event_type: string;
  entity_type: string;
  entity_id: string | null;
  outcome: "SUCCESS" | "FAILURE" | "DENIED";
  ip_address: string | null;
  details_json: Record<string, unknown>;
  blockchain_tx_id: string | null;
  created_at: string;
}

type NoneOrString = string | null;

export interface VerificationResult {
  id: string;
  evidence_id: string;
  evidence_code: string | null;
  evidence_title: string | null;
  verified_by_id: string;
  verified_by_name: string | null;
  uploaded_filename: string;
  computed_sha256: string;
  registered_sha256: string;
  result: "VERIFIED_MATCH" | "MISMATCH_MODIFIED";
  verdict_label: string;
  notes: string;
  blockchain_tx_id: string | null;
  blockchain_mode: "fabric" | "simulation";
  created_at: string;
}

export interface BlockchainTransaction {
  id: string;
  tx_id: string;
  block_number: number;
  previous_tx_hash: string;
  payload_hash: string;
  event_type: string;
  entity_type: string;
  entity_id: string;
  actor_id: string;
  actor_name: string | null;
  channel_name: string;
  chaincode_name: string;
  mode: "fabric" | "simulation";
  payload_json: Record<string, unknown>;
  signature: string;
  created_at: string;
}

export interface BlockchainStatus {
  configured_mode: "fabric" | "simulation";
  is_live_fabric: boolean;
  channel_name: string;
  chaincode_name: string;
  msp_id: string;
  total_transactions: number;
  fabric_transactions: number;
  simulation_transactions: number;
  chain_intact: boolean;
  broken_blocks: number[];
}

export interface RolePermissionMatrix {
  roles: UserRole[];
  matrix: Record<UserRole, Record<string, boolean>>;
  current_role: UserRole;
  current_permissions: Record<string, boolean>;
}

export interface AppNotification {
  id: string;
  title: string;
  message: string;
  category: string;
  link_path: string | null;
  source_entity_type?: string | null;
  source_entity_id?: string | null;
  is_read: boolean;
  created_at: string;
}

export interface ApprovalRequest {
  id: string;
  request_type: "CASE_CLOSURE" | "LEGAL_HOLD_RELEASE" | "EVIDENCE_ARCHIVE" | "EVIDENCE_DISPOSITION";
  entity_type: "case" | "evidence";
  entity_id: string;
  entity_label?: string | null;
  requested_by_id: string;
  requested_by_name: string | null;
  reason: string;
  status: "PENDING" | "ACCEPTED" | "APPROVED" | "REJECTED";
  reviewed_by_id: string | null;
  reviewed_by_name: string | null;
  review_note: string;
  reviewed_at: string | null;
  created_at: string;
}

export interface CaseAssignment {
  case_id: string;
  case_number: string;
  case_title: string;
  case_priority: string;
  case_status: string;
  case_role: string;
  assignment_status: "PENDING" | "ACCEPTED" | "REJECTED";
  assigned_by_id: string | null;
  assigned_by_name: string | null;
  assigned_at: string;
  responded_at: string | null;
  response_note: string;
}

export interface AdminOverview {
  total_users: number;
  active_users: number;
  inactive_users: number;
  verified_users: number;
  users_by_role: Record<string, number>;
  pending_approvals_count: number;
  pending_custody_count: number;
  pending_custody: {
    id: string;
    evidence_id: string;
    evidence_code: string;
    evidence_title: string;
    sender_name: string;
    receiver_name: string;
    location: string;
    created_at: string;
  }[];
  security_alerts_count: number;
  integrity_mismatch_count: number;
  access_audit_count: number;
  security_audit_count: number;
}

export interface SystemHealth {
  status: string;
  checked_at: string;
  environment: string;
  database: { dialect: string; connected: boolean; active_users: number };
  storage: { backend: string; healthy: boolean; endpoint: string; error?: string };
  blockchain: {
    configured_mode: "fabric" | "simulation";
    channel_name: string;
    chaincode_name: string;
    msp_id: string;
    chain_intact: boolean;
    total_transactions: number;
    fabric_gateway: { configured_mode: string; gateway_reachable: boolean; detail?: string; error?: string };
  };
  cryptography: { file_encryption: string; hashing: string; password_hashing: string; jwt_algorithm: string };
  email: { mode: string; smtp_host: string };
}

export interface AdminSystemConfig {
  app_env: string;
  storage_backend: string;
  minio_endpoint: string;
  minio_bucket: string;
  minio_secure: boolean;
  max_upload_size_bytes: number;
  fabric_mode: string;
  fabric_gateway_url: string;
  fabric_channel_name: string;
  fabric_chaincode_name: string;
  fabric_msp_id: string;
  email_mode: string;
  rate_limits: { api_per_min: number; auth_per_min: number; upload_per_min: number };
  secrets_configured: { jwt_secret: boolean; aes_256_key: boolean; fabric_hmac_key: boolean };
}

export interface DashboardSummary {
  metrics: {
    total_cases: number;
    active_cases: number;
    closed_cases: number;
    total_evidence: number;
    original_evidence: number;
    derivative_evidence: number;
    lineage_links: number;
    pending_transfers: number;
    verified_match: number;
    verified_mismatch: number;
    legal_hold_count: number;
    total_blockchain_tx: number;
    unread_notifications: number;
    pending_approvals: number;
  };
  blockchain: {
    mode: "fabric" | "simulation";
    channel: string;
    chaincode: string;
  };
  storage: {
    backend: string;
    healthy: boolean;
    endpoint: string;
    error?: string;
  };
  charts: {
    evidence_by_type: { type: string; count: number }[];
    audit_breakdown: { action: string; count: number }[];
  };
  recent_activity: {
    id: string;
    action: string;
    evidence_id: string;
    evidence_code: string | null;
    user_name: string | null;
    blockchain_tx_id: string | null;
    blockchain_mode: string;
    created_at: string;
  }[];
  recent_verifications: {
    id: string;
    evidence_id: string;
    evidence_code: string | null;
    result: "VERIFIED_MATCH" | "MISMATCH_MODIFIED";
    computed_sha256: string;
    created_at: string;
  }[];
  security_alerts: {
    id: string;
    event_type: string;
    outcome: string;
    actor_email: string;
    entity_type: string;
    created_at: string;
  }[];
}
