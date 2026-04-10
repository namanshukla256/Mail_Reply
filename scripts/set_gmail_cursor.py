from __future__ import annotations

import json
import sqlite3
import sys

DB_PATH = "data/n8n/database.sqlite"
WORKFLOW_ID = "RAUg8YV7x9inF9Fy"


def main() -> None:
    last_time_checked = int(sys.argv[1]) if len(sys.argv) > 1 else 0

    static_data = {
        "node:Gmail Trigger": {
            "Gmail Trigger": {
                "lastTimeChecked": last_time_checked,
                "possibleDuplicates": [],
            }
        }
    }

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        update workflow_entity
        set staticData=?,
            updatedAt=STRFTIME('%Y-%m-%d %H:%M:%f', 'NOW')
        where id=?
        """,
        (json.dumps(static_data, ensure_ascii=False), WORKFLOW_ID),
    )
    conn.commit()
    conn.close()

    print({"workflow_id": WORKFLOW_ID, "lastTimeChecked": last_time_checked})


if __name__ == "__main__":
    main()
