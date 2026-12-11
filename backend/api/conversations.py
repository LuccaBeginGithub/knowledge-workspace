import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from backend.api.ingestion import KB, ensure_kb
from backend.storage.database import connect

router = APIRouter()


@router.get("/conversations")
def list_conversations(request: Request, kb_id: KB = "default", limit: Annotated[int, Query(ge=1, le=100)] = 50):
    with connect(request.app.state.database, rows=True, read_only=True) as db:
        ensure_kb(db, kb_id)
        rows = db.execute(
            "SELECT c.thread_id,COALESCE(c.title,(SELECT substr(m.content,1,100) FROM messages m "
            "WHERE m.conversation_id=c.conversation_id AND m.role='user' ORDER BY m.rowid LIMIT 1)) AS title "
            "FROM conversations c WHERE c.kb_id=? ORDER BY "
            "(SELECT max(m.rowid) FROM messages m WHERE m.conversation_id=c.conversation_id) DESC, "
            "c.rowid DESC LIMIT ?", (kb_id, limit),
        )
        return [dict(row) for row in rows]


@router.get("/conversations/{thread_id}")
def conversation_messages(request: Request, thread_id: str, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True, read_only=True) as db:
        chat = db.execute("SELECT conversation_id FROM conversations WHERE thread_id=? AND kb_id=?",
                          (thread_id, kb_id)).fetchone()
        if chat is None:
            raise HTTPException(404, "Conversation not found.")
        rows = db.execute("SELECT message_id,role,content,citations,tool_calls,error,missing_citations,model_requested,"
                          "agent_trace IS NOT NULL AS has_agent_trace FROM messages "
                          "WHERE conversation_id=? ORDER BY rowid", (chat["conversation_id"],))
        messages = [dict(row) for row in rows]
    for message in messages:
        for key in ("citations", "tool_calls"):
            message[key] = json.loads(message[key] or "[]")
    return messages


@router.get("/conversations/{thread_id}/messages/{message_id}/trace")
def conversation_trace(request: Request, thread_id: str, message_id: str, kb_id: KB = "default"):
    with connect(request.app.state.database, read_only=True) as db:
        record = db.execute(
            "SELECT m.agent_trace FROM messages m JOIN conversations c USING(conversation_id) "
            "WHERE c.thread_id=? AND c.kb_id=? AND m.message_id=? AND m.role='assistant'",
            (thread_id, kb_id, message_id),
        ).fetchone()
    if record is None or record[0] is None:
        raise HTTPException(404, "Agent trace not found.")
    return json.loads(record[0])
