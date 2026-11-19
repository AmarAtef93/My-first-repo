"""SQLite database facade for Alexandria Home Care.

Explicit re-exports (what the rest of the app calls as ``db.<name>``) from:
- db_core: connection, schema init, stats, backups, audit log
- db_policies: process versions, FTS5 policies, embeddings, SOP approvals
- db_visits: clinical visits, patients, staff, Excel import/audit, merges
- db_audit: data quality audit, duplicates, quick-update, auto-clean
- db_requests: request workflow, schedules, pre-list, analytics, entity resolver
Add a name here when a new function is needed through ``db``.
"""

from db_core import (  # noqa: F401  (re-exported)
    backup_database,
    get_connection,
    get_db_stats,
    hash_text,
    init_db,
    list_database_backups,
    log_audit_event,
    query_audit_events,
    reconcile_multi_visit_packages,
    restore_database,
)
from db_policies import (  # noqa: F401  (re-exported)
    cache_embedding,
    delete_all_versions,
    get_all_policies,
    get_cached_embedding,
    get_sop_approval,
    insert_policy_passage,
    list_version_checkpoints,
    save_version_checkpoint,
    search_policies_fts,
    set_sop_approval,
)
from db_visits import (  # noqa: F401  (re-exported)
    add_physio_doctor,
    add_physio_patient,
    add_physio_visit,
    check_duplicate_receipt,
    clear_duplicate_alert,
    delete_physio_visit,
    edit_physio_visit,
    ensure_physio_seeded,
    fix_visit_receipt,
    get_excel_audit_report,
    get_patient_data_log,
    get_physio_data,
    get_receipt_cleanup_items,
    merge_physio_patients,
    restore_duplicate_alert,
    set_physio_target,
    settle_physio_visit_balance,
    update_physio_patient,
    validate_or_import_excel_file,
)
from db_audit import (  # noqa: F401  (re-exported)
    audit_data_quality,
    auto_fix_data_quality,
    check_duplicate_visit_candidate,
    quick_update_record,
)
from db_requests import (  # noqa: F401  (re-exported)
    HOMECARE_SERVICES,
    add_not_done_reason,
    backfill_legacy_visits_to_requests,
    batch_update_requests,
    confirm_all_complete_legacy_requests,
    create_request,
    create_visit_schedule,
    delete_done_request,
    set_request_amount,
    delete_request,
    delete_service_bundle,
    get_not_done_reasons,
    get_request,
    get_request_analytics,
    get_service_prelist,
    link_request_to_visit,
    list_requests,
    list_schedule,
    resolve_entity_detail,
    save_service_bundle,
    save_service_prelist_starred,
    seed_default_request_tables,
    transition_request_status,
    update_request,
)

__all__ = [
    "HOMECARE_SERVICES",
    "add_not_done_reason",
    "add_physio_doctor",
    "add_physio_patient",
    "add_physio_visit",
    "audit_data_quality",
    "auto_fix_data_quality",
    "backfill_legacy_visits_to_requests",
    "backup_database",
    "batch_update_requests",
    "cache_embedding",
    "check_duplicate_receipt",
    "check_duplicate_visit_candidate",
    "clear_duplicate_alert",
    "confirm_all_complete_legacy_requests",
    "create_request",
    "create_visit_schedule",
    "delete_all_versions",
    "delete_physio_visit",
    "delete_done_request",
    "set_request_amount",
    "delete_request",
    "delete_service_bundle",
    "edit_physio_visit",
    "ensure_physio_seeded",
    "fix_visit_receipt",
    "get_all_policies",
    "get_cached_embedding",
    "get_connection",
    "get_db_stats",
    "get_excel_audit_report",
    "get_not_done_reasons",
    "get_patient_data_log",
    "get_physio_data",
    "get_receipt_cleanup_items",
    "get_request",
    "get_request_analytics",
    "get_service_prelist",
    "get_sop_approval",
    "hash_text",
    "init_db",
    "insert_policy_passage",
    "link_request_to_visit",
    "list_database_backups",
    "list_requests",
    "list_schedule",
    "list_version_checkpoints",
    "log_audit_event",
    "merge_physio_patients",
    "query_audit_events",
    "quick_update_record",
    "reconcile_multi_visit_packages",
    "resolve_entity_detail",
    "restore_database",
    "restore_duplicate_alert",
    "save_service_bundle",
    "save_service_prelist_starred",
    "save_version_checkpoint",
    "search_policies_fts",
    "seed_default_request_tables",
    "set_physio_target",
    "set_sop_approval",
    "settle_physio_visit_balance",
    "transition_request_status",
    "update_physio_patient",
    "update_request",
    "validate_or_import_excel_file",
]

# Auto-initialize database on import
init_db()
ensure_physio_seeded(force_reset=False)
seed_default_request_tables()
backfill_legacy_visits_to_requests()
reconcile_multi_visit_packages()
try:                                    # Extended Care / Radiology records to their own service (once, backup first)
    import service_categories as _service_categories
    _service_categories.migrate_service_moves()
    import patient_names as _patient_names
    _patient_names.fill_missing_patient_names()   # names entered in one language get the other (empty ones only)
except Exception as _exc:               # never block start-up; it is retried on the next start
    import logging as _logging
    _logging.getLogger(__name__).warning("Service move not done: %s", _exc)
