"""CSV export of one session."""

import csv
import io

from backend.app.storage.db import EXPORT_COLUMNS, Database


def session_csv(db: Database, session_id: str) -> str:
    """Header = schema v1 field order + source, claim, session_id, rx_ts. Missing = empty cell."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(EXPORT_COLUMNS)
    writer.writerows(db.session_rows(session_id))
    return out.getvalue()
