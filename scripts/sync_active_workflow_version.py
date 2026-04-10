from __future__ import annotations

import sqlite3

DB_PATH = "data/n8n/database.sqlite"
WORKFLOW_ID = "RAUg8YV7x9inF9Fy"


def main() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    row = cur.execute(
        "select nodes, connections, activeVersionId from workflow_entity where id=?",
        (WORKFLOW_ID,),
    ).fetchone()
    if not row:
        raise RuntimeError("Workflow not found")

    nodes, connections, active_version_id = row
    if not active_version_id:
        raise RuntimeError("Workflow has no activeVersionId")

    updated = cur.execute(
        """
        update workflow_history
        set nodes=?,
            connections=?,
            updatedAt=STRFTIME('%Y-%m-%d %H:%M:%f', 'NOW')
        where workflowId=? and versionId=?
        """,
        (nodes, connections, WORKFLOW_ID, active_version_id),
    ).rowcount

    conn.commit()
    conn.close()

    print(
        {
            "workflow_id": WORKFLOW_ID,
            "active_version_id": active_version_id,
            "updated_history_rows": updated,
        }
    )


if __name__ == "__main__":
    main()
