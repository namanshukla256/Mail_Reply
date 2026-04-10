from __future__ import annotations

import argparse
import json
import secrets
import sqlite3
import string
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "n8n" / "database.sqlite"
DEFAULT_SCHEMA = ROOT / "workflows" / "normalized_mail_schema.json"
DEFAULT_WORKFLOW_OUTPUT = ROOT / "workflows" / "mail_reply_demo.workflow.json"


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    type: str
    required: bool
    unique: bool


def load_schema(schema_path: Path) -> tuple[str, list[ColumnSpec]]:
    payload = json.loads(schema_path.read_text(encoding="utf-8"))
    columns = [
        ColumnSpec(
            name=column["name"],
            type=column["type"],
            required=bool(column.get("required", False)),
            unique=bool(column.get("unique", False)),
        )
        for column in payload["columns"]
    ]
    return payload["tableName"], columns


def short_id(length: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def sqlite_column_type(column_type: str) -> str:
    mapping = {
        "string": "TEXT",
        "json": "TEXT",
        "datetime": "datetime(3)",
        "number": "REAL",
        "boolean": "BOOLEAN",
    }
    return mapping.get(column_type, "TEXT")


def q(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def fetch_one(conn: sqlite3.Connection, query: str, params: tuple[Any, ...]) -> sqlite3.Row:
    row = conn.execute(query, params).fetchone()
    if row is None:
        raise RuntimeError(f"Query returned no rows: {query}")
    return row


def workflow_object(
    *,
    table_id: str,
    project: sqlite3.Row,
    gmail_credential: sqlite3.Row,
) -> dict[str, Any]:
    workflow_id = short_id()
    now = iso_now()

    node_ids = {
        "Gmail Trigger": str(uuid.uuid4()),
        "Normalize Message": str(uuid.uuid4()),
        "Filter New Messages": str(uuid.uuid4()),
        "Classifier Decision": str(uuid.uuid4()),
        "Prepare Mail Event Row": str(uuid.uuid4()),
        "Upsert Classified Record": str(uuid.uuid4()),
        "If Ignore": str(uuid.uuid4()),
        "Mark Ignored": str(uuid.uuid4()),
        "Update Ignored Row": str(uuid.uuid4()),
        "If Review": str(uuid.uuid4()),
        "Mark Pending Review": str(uuid.uuid4()),
        "Update Review Row": str(uuid.uuid4()),
        "If Live Replies Enabled": str(uuid.uuid4()),
        "Mark Live Disabled Review": str(uuid.uuid4()),
        "Update Live Disabled Row": str(uuid.uuid4()),
        "Fetch Replied Rows": str(uuid.uuid4()),
        "Enforce Daily Reply Limit": str(uuid.uuid4()),
        "If Daily Limit Allows": str(uuid.uuid4()),
        "Mark Daily Limit Review": str(uuid.uuid4()),
        "Update Daily Limit Row": str(uuid.uuid4()),
        "Has Review Notification Email": str(uuid.uuid4()),
        "Send Review Notification": str(uuid.uuid4()),
        "Send Gmail Reply": str(uuid.uuid4()),
        "Finalize Send Result": str(uuid.uuid4()),
        "Update Send Result": str(uuid.uuid4()),
    }

    gmail_credentials = {
        "gmailOAuth2": {
            "id": gmail_credential["id"],
            "name": gmail_credential["name"],
        }
    }

    normalize_expr = """
={{(() => {
    const fromValue = $json.from;
    let rawFrom = '';

    if (typeof fromValue === 'string') {
        rawFrom = fromValue.trim();
    } else if (fromValue && typeof fromValue === 'object') {
        const nested = fromValue.value;
        if (Array.isArray(nested) && nested.length > 0 && nested[0] && typeof nested[0] === 'object') {
            const first = nested[0];
            rawFrom = String(first.address || first.email || '').trim();
            if (first.name && rawFrom) {
                rawFrom = `${String(first.name).trim()} <${rawFrom}>`;
            }
        } else if (nested && typeof nested === 'object') {
            rawFrom = String(nested.address || nested.email || '').trim();
        }

        if (!rawFrom) {
            rawFrom = String(fromValue.text || fromValue.email || fromValue.address || '').trim();
        }
    }

    if (!rawFrom && $json.headers && typeof $json.headers === 'object') {
        rawFrom = String($json.headers.from || $json.headers.From || '').trim();
    }

    const emailMatch = rawFrom.match(/<([^>]+)>/);
    const senderEmail = (emailMatch ? emailMatch[1] : rawFrom).replace(/^["']|["']$/g, '').trim().toLowerCase();
    const namePart = emailMatch ? rawFrom.replace(/<[^>]+>/, '').replace(/["']/g, '').trim() : '';
  const senderName = namePart || (senderEmail.includes('@') ? senderEmail.split('@')[0] : senderEmail || 'sender');
  const rawHeaders = Array.isArray($json.headers)
    ? Object.fromEntries($json.headers.map((header) => [String(header.name || '').toLowerCase(), String(header.value || '')]))
    : ($json.headers || {});

  return {
    message_id: String($json.id || $json.messageId || ''),
    thread_id: String($json.threadId || ''),
    sender_email: senderEmail,
    sender_name: senderName,
    subject: String($json.subject || ''),
    body: String($json.text || $json.snippet || ''),
    headers: rawHeaders,
    received_at: $json.date || $now.toISO(),
  };
})()}}
""".strip()

    prepare_row_expr = """
={{(() => {
  const record = { ...$json.normalized_record };
  record.reasons = JSON.stringify(record.reasons || []);
  return record;
})()}}
""".strip()

    pending_review_expr = """
={{({
    ...(($json && typeof $json === 'object') ? $json : {}),
  status: 'pending_review',
  error_message: $json.error_message || 'Manual review required',
})}}
""".strip()

    live_disabled_expr = """
={{({
    ...(($json && typeof $json === 'object') ? $json : {}),
  status: 'pending_review',
  error_message: 'Live replies disabled via LIVE_REPLY_ENABLED=false',
})}}
""".strip()

    daily_limit_review_expr = """
={{({
    ...(($json && typeof $json === 'object') ? $json : {}),
  status: 'pending_review',
  error_message: $json.review_reason || 'Daily auto reply limit reached',
})}}
""".strip()

    ignored_expr = """
={{({
    ...(($json && typeof $json === 'object') ? $json : {}),
  status: 'ignored',
  error_code: null,
  error_message: null,
})}}
""".strip()

    daily_limit_js = """
const original = $items('Upsert Classified Record')[0].json;
const maxReplies = Number($env.MAX_AUTO_REPLIES_PER_DAY || 10);
const today = new Date().toISOString().slice(0, 10);
const repliedToday = items.filter((item) => {
  const sentAt = item.json.sent_at;
  return typeof sentAt === 'string' && sentAt.slice(0, 10) === today && item.json.status === 'replied';
}).length;

return [
  {
    json: {
      ...original,
      today_reply_count: repliedToday,
      max_auto_replies_per_day: maxReplies,
      auto_reply_allowed: maxReplies <= 0 || repliedToday < maxReplies,
      review_reason:
        maxReplies > 0 && repliedToday >= maxReplies
          ? `Daily auto reply limit reached (${repliedToday}/${maxReplies})`
          : '',
    },
  },
];
""".strip()

    finalize_send_js = """
const original = $items('Upsert Classified Record')[0].json;
const response = $json || {};
const errorPayload = response.error || null;

if (errorPayload) {
  return {
    json: {
      ...original,
      status: 'failed',
      send_attempts: Number(original.send_attempts || 0) + 1,
      error_code: String(errorPayload.code || 'gmail_reply_failed'),
      error_message:
        typeof errorPayload === 'string'
          ? errorPayload
          : String(errorPayload.message || JSON.stringify(errorPayload)),
    },
  };
}

return {
  json: {
    ...original,
    status: 'replied',
    send_attempts: Number(original.send_attempts || 0) + 1,
    reply_message_id: response.id || null,
    sent_at: new Date().toISOString(),
    error_code: null,
    error_message: null,
  },
};
""".strip()

    review_message = """
={{`A message needs manual review.

Subject: ${$json.subject || ''}
From: ${$json.sender_email || ''}
Category: ${$json.category || ''}
Decision: ${$json.decision || ''}
Confidence: ${$json.confidence ?? ''}
Status: ${$json.status || ''}
Reason: ${$json.error_message || $json.review_reason || 'Manual review required'}

Draft reply:
${$json.reply_body || '(none)'}`}}
""".strip()

    nodes: list[dict[str, Any]] = [
        {
            "parameters": {
                "pollTimes": {"item": [{"mode": "everyMinute"}]},
                "simple": False,
                "filters": {"readStatus": "unread"},
                "options": {},
            },
            "type": "n8n-nodes-base.gmailTrigger",
            "typeVersion": 1.3,
            "position": [0, 0],
            "id": node_ids["Gmail Trigger"],
            "name": "Gmail Trigger",
            "credentials": gmail_credentials,
        },
        {
            "parameters": {
                "mode": "raw",
                "jsonOutput": normalize_expr,
                "includeOtherFields": False,
                "options": {},
            },
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [220, 0],
            "id": node_ids["Normalize Message"],
            "name": "Normalize Message",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "rowNotExists",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "message_id",
                            "condition": "eq",
                            "keyValue": "={{$json.message_id}}",
                        }
                    ]
                },
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [460, 0],
            "id": node_ids["Filter New Messages"],
            "name": "Filter New Messages",
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://classifier:8000/classify",
                "authentication": "none",
                "sendBody": True,
                "contentType": "json",
                "specifyBody": "json",
                "jsonBody": "={{$json}}",
                "options": {
                    "response": {"response": {"responseFormat": "json"}}
                },
            },
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.4,
            "position": [700, 0],
            "id": node_ids["Classifier Decision"],
            "name": "Classifier Decision",
        },
        {
            "parameters": {
                "mode": "raw",
                "jsonOutput": prepare_row_expr,
                "includeOtherFields": False,
                "options": {},
            },
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [940, 0],
            "id": node_ids["Prepare Mail Event Row"],
            "name": "Prepare Mail Event Row",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "upsert",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "message_id",
                            "condition": "eq",
                            "keyValue": "={{$json.message_id}}",
                        }
                    ]
                },
                "columns": {
                    "mappingMode": "autoMapInputData",
                    "value": None,
                },
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [1180, 0],
            "id": node_ids["Upsert Classified Record"],
            "name": "Upsert Classified Record",
        },
        {
            "parameters": {
                "conditions": {
                    "string": [
                        {
                            "value1": "={{$json.decision}}",
                            "operation": "equal",
                            "value2": "ignore",
                        }
                    ]
                }
            },
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1420, 0],
            "id": node_ids["If Ignore"],
            "name": "If Ignore",
        },
        {
            "parameters": {
                "mode": "raw",
                "jsonOutput": ignored_expr,
                "includeOtherFields": False,
                "options": {},
            },
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [1660, -180],
            "id": node_ids["Mark Ignored"],
            "name": "Mark Ignored",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "update",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "message_id",
                            "condition": "eq",
                            "keyValue": "={{$json.message_id}}",
                        }
                    ]
                },
                "columns": {
                    "mappingMode": "autoMapInputData",
                    "value": None,
                },
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [1900, -180],
            "id": node_ids["Update Ignored Row"],
            "name": "Update Ignored Row",
        },
        {
            "parameters": {
                "conditions": {
                    "string": [
                        {
                            "value1": "={{$json.decision}}",
                            "operation": "equal",
                            "value2": "review",
                        }
                    ]
                }
            },
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1660, 80],
            "id": node_ids["If Review"],
            "name": "If Review",
        },
        {
            "parameters": {
                "mode": "raw",
                "jsonOutput": pending_review_expr,
                "includeOtherFields": False,
                "options": {},
            },
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [1900, -20],
            "id": node_ids["Mark Pending Review"],
            "name": "Mark Pending Review",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "update",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "message_id",
                            "condition": "eq",
                            "keyValue": "={{$json.message_id}}",
                        }
                    ]
                },
                "columns": {
                    "mappingMode": "autoMapInputData",
                    "value": None,
                },
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [2140, -20],
            "id": node_ids["Update Review Row"],
            "name": "Update Review Row",
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [
                        {
                            "value1": "={{$env.LIVE_REPLY_ENABLED === 'true'}}",
                            "operation": "equal",
                            "value2": True,
                        }
                    ]
                }
            },
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1900, 220],
            "id": node_ids["If Live Replies Enabled"],
            "name": "If Live Replies Enabled",
        },
        {
            "parameters": {
                "mode": "raw",
                "jsonOutput": live_disabled_expr,
                "includeOtherFields": False,
                "options": {},
            },
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [2140, 380],
            "id": node_ids["Mark Live Disabled Review"],
            "name": "Mark Live Disabled Review",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "update",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "message_id",
                            "condition": "eq",
                            "keyValue": "={{$json.message_id}}",
                        }
                    ]
                },
                "columns": {
                    "mappingMode": "autoMapInputData",
                    "value": None,
                },
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [2380, 380],
            "id": node_ids["Update Live Disabled Row"],
            "name": "Update Live Disabled Row",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "get",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "status",
                            "condition": "eq",
                            "keyValue": "replied",
                        }
                    ]
                },
                "returnAll": True,
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [2140, 140],
            "id": node_ids["Fetch Replied Rows"],
            "name": "Fetch Replied Rows",
            "alwaysOutputData": True,
        },
        {
            "parameters": {
                "mode": "runOnceForAllItems",
                "language": "javaScript",
                "jsCode": daily_limit_js,
            },
            "type": "n8n-nodes-base.code",
            "typeVersion": 2,
            "position": [2380, 140],
            "id": node_ids["Enforce Daily Reply Limit"],
            "name": "Enforce Daily Reply Limit",
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [
                        {
                            "value1": "={{$json.auto_reply_allowed}}",
                            "operation": "equal",
                            "value2": True,
                        }
                    ]
                }
            },
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [2620, 140],
            "id": node_ids["If Daily Limit Allows"],
            "name": "If Daily Limit Allows",
        },
        {
            "parameters": {
                "mode": "raw",
                "jsonOutput": daily_limit_review_expr,
                "includeOtherFields": False,
                "options": {},
            },
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [2860, 300],
            "id": node_ids["Mark Daily Limit Review"],
            "name": "Mark Daily Limit Review",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "update",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "message_id",
                            "condition": "eq",
                            "keyValue": "={{$json.message_id}}",
                        }
                    ]
                },
                "columns": {
                    "mappingMode": "autoMapInputData",
                    "value": None,
                },
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [3100, 300],
            "id": node_ids["Update Daily Limit Row"],
            "name": "Update Daily Limit Row",
        },
        {
            "parameters": {
                "conditions": {
                    "string": [
                        {
                            "value1": "={{$env.REVIEW_NOTIFICATION_EMAIL || ''}}",
                            "operation": "isNotEmpty",
                        }
                    ]
                }
            },
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [3340, 60],
            "id": node_ids["Has Review Notification Email"],
            "name": "Has Review Notification Email",
        },
        {
            "parameters": {
                "authentication": "oAuth2",
                "resource": "message",
                "operation": "send",
                "sendTo": "={{$env.REVIEW_NOTIFICATION_EMAIL}}",
                "subject": "={{`Review needed: ${$json.subject || 'New email'}`}}",
                "emailType": "text",
                "message": review_message,
                "options": {},
            },
            "type": "n8n-nodes-base.gmail",
            "typeVersion": 2.2,
            "position": [3580, 60],
            "id": node_ids["Send Review Notification"],
            "name": "Send Review Notification",
            "credentials": gmail_credentials,
        },
        {
            "parameters": {
                "authentication": "oAuth2",
                "resource": "message",
                "operation": "reply",
                "messageId": "={{$json.message_id}}",
                "emailType": "text",
                "message": "={{$json.reply_body}}",
                "options": {"replyToSenderOnly": True},
            },
            "type": "n8n-nodes-base.gmail",
            "typeVersion": 2.2,
            "position": [2860, 40],
            "id": node_ids["Send Gmail Reply"],
            "name": "Send Gmail Reply",
            "credentials": gmail_credentials,
            "onError": "continueRegularOutput",
        },
        {
            "parameters": {
                "mode": "runOnceForEachItem",
                "language": "javaScript",
                "jsCode": finalize_send_js,
            },
            "type": "n8n-nodes-base.code",
            "typeVersion": 2,
            "position": [3100, 40],
            "id": node_ids["Finalize Send Result"],
            "name": "Finalize Send Result",
        },
        {
            "parameters": {
                "resource": "row",
                "operation": "update",
                "dataTableId": {"mode": "list", "value": table_id},
                "matchType": "allConditions",
                "filters": {
                    "conditions": [
                        {
                            "keyName": "message_id",
                            "condition": "eq",
                            "keyValue": "={{$json.message_id}}",
                        }
                    ]
                },
                "columns": {
                    "mappingMode": "autoMapInputData",
                    "value": None,
                },
            },
            "type": "n8n-nodes-base.dataTable",
            "typeVersion": 1.1,
            "position": [3340, 40],
            "id": node_ids["Update Send Result"],
            "name": "Update Send Result",
        },
    ]

    connections = {
        "Gmail Trigger": {
            "main": [[{"node": "Normalize Message", "type": "main", "index": 0}]]
        },
        "Normalize Message": {
            "main": [[{"node": "Filter New Messages", "type": "main", "index": 0}]]
        },
        "Filter New Messages": {
            "main": [[{"node": "Classifier Decision", "type": "main", "index": 0}]]
        },
        "Classifier Decision": {
            "main": [[{"node": "Prepare Mail Event Row", "type": "main", "index": 0}]]
        },
        "Prepare Mail Event Row": {
            "main": [[{"node": "Upsert Classified Record", "type": "main", "index": 0}]]
        },
        "Upsert Classified Record": {
            "main": [[{"node": "If Ignore", "type": "main", "index": 0}]]
        },
        "If Ignore": {
            "main": [
                [{"node": "Mark Ignored", "type": "main", "index": 0}],
                [{"node": "If Review", "type": "main", "index": 0}],
            ]
        },
        "Mark Ignored": {
            "main": [[{"node": "Update Ignored Row", "type": "main", "index": 0}]]
        },
        "If Review": {
            "main": [
                [{"node": "Mark Pending Review", "type": "main", "index": 0}],
                [{"node": "If Live Replies Enabled", "type": "main", "index": 0}],
            ]
        },
        "Mark Pending Review": {
            "main": [[{"node": "Update Review Row", "type": "main", "index": 0}]]
        },
        "Update Review Row": {
            "main": [[{"node": "Has Review Notification Email", "type": "main", "index": 0}]]
        },
        "If Live Replies Enabled": {
            "main": [
                [{"node": "Fetch Replied Rows", "type": "main", "index": 0}],
                [{"node": "Mark Live Disabled Review", "type": "main", "index": 0}],
            ]
        },
        "Mark Live Disabled Review": {
            "main": [
                [{"node": "Update Live Disabled Row", "type": "main", "index": 0}]
            ]
        },
        "Update Live Disabled Row": {
            "main": [[{"node": "Has Review Notification Email", "type": "main", "index": 0}]]
        },
        "Fetch Replied Rows": {
            "main": [
                [{"node": "Enforce Daily Reply Limit", "type": "main", "index": 0}]
            ]
        },
        "Enforce Daily Reply Limit": {
            "main": [[{"node": "If Daily Limit Allows", "type": "main", "index": 0}]]
        },
        "If Daily Limit Allows": {
            "main": [
                [{"node": "Send Gmail Reply", "type": "main", "index": 0}],
                [{"node": "Mark Daily Limit Review", "type": "main", "index": 0}],
            ]
        },
        "Mark Daily Limit Review": {
            "main": [
                [{"node": "Update Daily Limit Row", "type": "main", "index": 0}]
            ]
        },
        "Update Daily Limit Row": {
            "main": [[{"node": "Has Review Notification Email", "type": "main", "index": 0}]]
        },
        "Has Review Notification Email": {
            "main": [
                [{"node": "Send Review Notification", "type": "main", "index": 0}],
                [],
            ]
        },
        "Send Gmail Reply": {
            "main": [[{"node": "Finalize Send Result", "type": "main", "index": 0}]]
        },
        "Finalize Send Result": {
            "main": [[{"node": "Update Send Result", "type": "main", "index": 0}]]
        },
    }

    return {
        "updatedAt": now,
        "createdAt": now,
        "id": workflow_id,
        "name": "Mail Reply Demo - Gmail Intake",
        "description": "Generated workflow export for the Gmail + classifier + Data Table demo.",
        "active": False,
        "isArchived": False,
        "nodes": nodes,
        "connections": connections,
        "settings": {"executionOrder": "v1", "binaryMode": "separate"},
        "staticData": None,
        "meta": {"templateCredsSetupCompleted": True},
        "pinData": {},
        "versionId": str(uuid.uuid4()),
        "activeVersionId": None,
        "versionCounter": 1,
        "triggerCount": 0,
        "tags": [],
        "shared": [
            {
                "updatedAt": now,
                "createdAt": now,
                "role": "workflow:owner",
                "workflowId": workflow_id,
                "projectId": project["id"],
                "project": {
                    "updatedAt": project["updatedAt"],
                    "createdAt": project["createdAt"],
                    "id": project["id"],
                    "name": project["name"],
                    "type": project["type"],
                    "icon": project["icon"],
                    "description": project["description"],
                    "creatorId": project["creatorId"],
                },
            }
        ],
        "versionMetadata": {"name": None, "description": None},
    }


def ensure_columns(
    conn: sqlite3.Connection,
    *,
    table_id: str,
    table_name: str,
    columns: list[ColumnSpec],
    sync_schema: bool,
) -> dict[str, list[str]]:
    physical_table = f"data_table_user_{table_id}"
    metadata_rows = conn.execute(
        """
        SELECT name, type, "index"
        FROM data_table_column
        WHERE dataTableId = ?
        ORDER BY "index"
        """,
        (table_id,),
    ).fetchall()
    metadata = {row["name"]: row for row in metadata_rows}
    actual_rows = conn.execute(f"PRAGMA table_info({q(physical_table)})").fetchall()
    actual = {row["name"]: row for row in actual_rows}
    missing_metadata: list[str] = []
    missing_actual: list[str] = []

    max_index = max((row["index"] for row in metadata_rows), default=-1)
    for column in columns:
        if column.name not in actual:
            missing_actual.append(column.name)
            if sync_schema:
                conn.execute(
                    f"ALTER TABLE {q(physical_table)} ADD COLUMN {q(column.name)} {sqlite_column_type(column.type)}"
                )
        if column.name not in metadata:
            missing_metadata.append(column.name)
            if sync_schema:
                max_index += 1
                conn.execute(
                    """
                    INSERT INTO data_table_column (id, name, type, "index", dataTableId)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (short_id(), column.name, column.type, max_index, table_id),
                )

    unique_index_name = f"uq_{table_name}_message_id"
    index_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
        (unique_index_name,),
    ).fetchone()
    if not index_exists and sync_schema:
        conn.execute(
            f"CREATE UNIQUE INDEX {q(unique_index_name)} ON {q(physical_table)} ({q('message_id')})"
        )

    return {
        "missing_metadata": missing_metadata,
        "missing_actual": missing_actual,
        "unique_index_created": [] if index_exists or not sync_schema else [unique_index_name],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync n8n Data Table schema and generate a workflow export for the mail reply demo."
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Path to n8n SQLite database")
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA,
        help="Path to normalized mail schema JSON",
    )
    parser.add_argument(
        "--workflow-output",
        type=Path,
        default=DEFAULT_WORKFLOW_OUTPUT,
        help="Where to write the generated workflow export JSON",
    )
    parser.add_argument(
        "--sync-schema",
        action="store_true",
        help="Apply missing Data Table columns and the message_id unique index to the SQLite database",
    )
    args = parser.parse_args()

    table_name, schema_columns = load_schema(args.schema)
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row

    table = fetch_one(
        conn,
        "SELECT id, name, projectId FROM data_table WHERE name = ?",
        (table_name,),
    )
    project = fetch_one(
        conn,
        'SELECT id, name, type, icon, description, creatorId, createdAt, updatedAt FROM project WHERE id = ?',
        (table["projectId"],),
    )
    gmail_credential = fetch_one(
        conn,
        """
        SELECT id, name, updatedAt
        FROM credentials_entity
        WHERE type = 'gmailOAuth2'
        ORDER BY updatedAt DESC
        LIMIT 1
        """,
        (),
    )

    schema_result = ensure_columns(
        conn,
        table_id=table["id"],
        table_name=table_name,
        columns=schema_columns,
        sync_schema=args.sync_schema,
    )

    if args.sync_schema:
        conn.commit()

    workflow_payload = [workflow_object(
        table_id=table["id"],
        project=project,
        gmail_credential=gmail_credential,
    )]
    args.workflow_output.write_text(
        json.dumps(workflow_payload, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"mail_events table id: {table['id']}")
    print(f"gmail credential: {gmail_credential['name']} ({gmail_credential['id']})")
    if schema_result["missing_actual"] or schema_result["missing_metadata"]:
        action = "applied" if args.sync_schema else "detected"
        print(f"{action} missing physical columns: {', '.join(schema_result['missing_actual']) or 'none'}")
        print(f"{action} missing metadata columns: {', '.join(schema_result['missing_metadata']) or 'none'}")
    else:
        print("schema already aligned with normalized_mail_schema.json")
    if schema_result["unique_index_created"]:
        print(f"created unique index: {', '.join(schema_result['unique_index_created'])}")
    print(f"workflow export written to: {args.workflow_output}")


if __name__ == "__main__":
    main()
