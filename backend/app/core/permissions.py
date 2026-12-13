"""Four-role RBAC definitions, legacy role mapping, and authoritative permission matrix."""

from __future__ import annotations

from typing import Final, Literal

RoleName = Literal[
    "Police Officer",
    "Forensic Investigator",
    "Senior Investigator",
    "Administrator",
]

OperationalRoleName = Literal[
    "Police Officer",
    "Forensic Investigator",
    "Senior Investigator",
]

SYSTEM_ROLES: Final[tuple[RoleName, ...]] = (
    "Police Officer",
    "Forensic Investigator",
    "Senior Investigator",
    "Administrator",
)

OPERATIONAL_ROLES: Final[tuple[OperationalRoleName, ...]] = (
    "Police Officer",
    "Forensic Investigator",
    "Senior Investigator",
)

ROLE_ALIASES: Final[dict[str, RoleName]] = {
    "Investigator": "Forensic Investigator",
    "Verifier": "Senior Investigator",
    "Senior Investigator / Supervisor": "Senior Investigator",
    "Police Officer": "Police Officer",
    "Forensic Investigator": "Forensic Investigator",
    "Senior Investigator": "Senior Investigator",
    "Administrator": "Administrator",
}

ROLE_POLICE_OFFICER: Final[RoleName] = "Police Officer"
ROLE_FORENSIC_INVESTIGATOR: Final[RoleName] = "Forensic Investigator"
ROLE_SUPERVISOR: Final[RoleName] = "Senior Investigator"
ROLE_ADMIN: Final[RoleName] = "Administrator"

# Backend enforcement groups (authoritative server-side RBAC)
CAN_READ_ALL_CASES: Final[tuple[str, ...]] = (ROLE_SUPERVISOR, ROLE_ADMIN)
CAN_CREATE_CASE: Final[tuple[str, ...]] = (ROLE_POLICE_OFFICER, ROLE_FORENSIC_INVESTIGATOR, ROLE_ADMIN)
CAN_EDIT_CASE: Final[tuple[str, ...]] = (ROLE_POLICE_OFFICER, ROLE_FORENSIC_INVESTIGATOR, ROLE_SUPERVISOR, ROLE_ADMIN)
CAN_CLOSE_CASE: Final[tuple[str, ...]] = (ROLE_FORENSIC_INVESTIGATOR, ROLE_SUPERVISOR, ROLE_ADMIN)
CAN_DELETE_EMPTY_CASE: Final[tuple[str, ...]] = (ROLE_FORENSIC_INVESTIGATOR, ROLE_ADMIN)

CAN_REGISTER_EVIDENCE: Final[tuple[str, ...]] = (ROLE_POLICE_OFFICER, ROLE_FORENSIC_INVESTIGATOR, ROLE_ADMIN)
CAN_EDIT_EVIDENCE_META: Final[tuple[str, ...]] = (ROLE_POLICE_OFFICER, ROLE_FORENSIC_INVESTIGATOR, ROLE_ADMIN)
CAN_DERIVE_EVIDENCE: Final[tuple[str, ...]] = (ROLE_FORENSIC_INVESTIGATOR, ROLE_ADMIN)
CAN_PLACE_LEGAL_HOLD: Final[tuple[str, ...]] = (ROLE_FORENSIC_INVESTIGATOR, ROLE_SUPERVISOR, ROLE_ADMIN)
CAN_RELEASE_LEGAL_HOLD: Final[tuple[str, ...]] = (ROLE_ADMIN,)
CAN_ARCHIVE_EVIDENCE: Final[tuple[str, ...]] = (ROLE_FORENSIC_INVESTIGATOR, ROLE_SUPERVISOR, ROLE_ADMIN)
CAN_DISPOSE_EVIDENCE: Final[tuple[str, ...]] = (ROLE_ADMIN,)

CAN_INITIATE_CUSTODY: Final[tuple[str, ...]] = (ROLE_POLICE_OFFICER, ROLE_FORENSIC_INVESTIGATOR, ROLE_ADMIN)
CAN_CREATE_APPROVAL_REQUEST: Final[tuple[str, ...]] = (ROLE_POLICE_OFFICER, ROLE_FORENSIC_INVESTIGATOR, ROLE_ADMIN)
CAN_REVIEW_APPROVALS: Final[tuple[str, ...]] = (ROLE_SUPERVISOR, ROLE_ADMIN)
CAN_MANAGE_USERS: Final[tuple[str, ...]] = (ROLE_ADMIN,)


PERMISSION_MATRIX: Final[dict[str, dict[str, bool]]] = {
    ROLE_POLICE_OFFICER: {
        "case_create": True,
        "case_edit_assigned": True,
        "case_close": False,
        "case_delete_empty": False,
        "case_read_all": False,
        "evidence_register_original": True,
        "evidence_derive": False,
        "evidence_edit_metadata": True,
        "evidence_legal_hold_place": False,
        "evidence_legal_hold_release": False,
        "evidence_archive": False,
        "evidence_dispose": False,
        "custody_initiate_transfer": True,
        "custody_acknowledge_assigned": True,
        "integrity_verify": True,
        "audit_access_export": True,
        "audit_security_global": False,
        "approval_request": True,
        "approval_review": False,
        "admin_user_management": False,
        "admin_system_config": False,
    },
    ROLE_FORENSIC_INVESTIGATOR: {
        "case_create": True,
        "case_edit_assigned": True,
        "case_close": True,
        "case_delete_empty": True,
        "case_read_all": False,
        "evidence_register_original": True,
        "evidence_derive": True,
        "evidence_edit_metadata": True,
        "evidence_legal_hold_place": True,
        "evidence_legal_hold_release": False,
        "evidence_archive": True,
        "evidence_dispose": False,
        "custody_initiate_transfer": True,
        "custody_acknowledge_assigned": True,
        "integrity_verify": True,
        "audit_access_export": True,
        "audit_security_global": False,
        "approval_request": True,
        "approval_review": False,
        "admin_user_management": False,
        "admin_system_config": False,
    },
    ROLE_SUPERVISOR: {
        "case_create": False,
        "case_edit_assigned": True,
        "case_close": True,
        "case_delete_empty": False,
        "case_read_all": True,
        "evidence_register_original": False,
        "evidence_derive": False,
        "evidence_edit_metadata": False,
        "evidence_legal_hold_place": True,
        "evidence_legal_hold_release": False,
        "evidence_archive": True,
        "evidence_dispose": False,
        "custody_initiate_transfer": False,
        "custody_acknowledge_assigned": True,
        "integrity_verify": True,
        "audit_access_export": True,
        "audit_security_global": True,
        "approval_request": False,
        "approval_review": True,
        "admin_user_management": False,
        "admin_system_config": False,
    },
    ROLE_ADMIN: {
        "case_create": True,
        "case_edit_assigned": True,
        "case_close": True,
        "case_delete_empty": True,
        "case_read_all": True,
        "evidence_register_original": True,
        "evidence_derive": True,
        "evidence_edit_metadata": True,
        "evidence_legal_hold_place": True,
        "evidence_legal_hold_release": True,
        "evidence_archive": True,
        "evidence_dispose": True,
        "custody_initiate_transfer": True,
        "custody_acknowledge_assigned": True,
        "integrity_verify": True,
        "audit_access_export": True,
        "audit_security_global": True,
        "approval_request": True,
        "approval_review": True,
        "admin_user_management": True,
        "admin_system_config": True,
    },
}


def normalize_role(role: str) -> str:
    """Resolve legacy or canonical role names safely without failing on existing records."""
    return ROLE_ALIASES.get(role, role)
