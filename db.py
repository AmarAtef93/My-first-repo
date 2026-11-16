"""SQLite Database and Vector Storage Engine for Alexandria Home Care (Domain Facade).

Re-exports all symbols from:
- db_core: connection, schema init, stats, backups
- db_policies: process versions, FTS5 policies, embeddings, SOP approvals
- db_visits: clinical visits, patients, staff, Excel import/audit
- db_audit: data quality audit, duplicates, quick-update, auto-clean
- db_requests: 4-stage request workflow, pre-list, analytics, entity resolver
"""

from db_core import *  # noqa: F401, F403
from db_policies import *  # noqa: F401, F403
from db_visits import *  # noqa: F401, F403
from db_audit import *  # noqa: F401, F403
from db_requests import *  # noqa: F401, F403

# Auto-initialize database on import
init_db()
ensure_physio_seeded(force_reset=False)
seed_default_request_tables()
backfill_legacy_visits_to_requests()
reconcile_multi_visit_packages()
