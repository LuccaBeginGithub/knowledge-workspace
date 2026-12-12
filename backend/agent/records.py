import json
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid4, uuid5

from llama_index.core.llms import ChatMessage

from backend.agent.citations import LABEL, missing_citations
from backend.retrieval.scope import RetrievalError
from backend.storage.database import connect


@dataclass
class RunRecord:
    database: object
    conversation_id: str
    model: str
    model_returned: str | None = None

    @classmethod
    def start(cls, database, kb_id, thread_id, model):
        identifier = uuid5(NAMESPACE_URL, f"workspace/{kb_id}/{thread_id}").hex
        with connect(database) as db:
            db.execute("INSERT INTO conversations(conversation_id,kb_id,thread_id) VALUES (?,?,?) "
                       "ON CONFLICT(thread_id) DO NOTHING", (identifier, kb_id, thread_id))
            owner = db.execute("SELECT kb_id,conversation_id FROM conversations WHERE thread_id=?",
                               (thread_id,)).fetchone()
            if owner[0] != kb_id:
                raise RetrievalError("The conversation belongs to a different knowledge base.")
        return cls(database, owner[1], model)

    def history(self):
        with connect(self.database, read_only=True) as db:
            rows = db.execute(
                "SELECT role,content FROM (SELECT rowid,role,content,error,lead(error) OVER (ORDER BY rowid) AS next_error "
                "FROM messages WHERE conversation_id=? AND role IN ('user','assistant')) "
                "WHERE error IS NULL AND (role='assistant' OR next_error IS NULL) ORDER BY rowid",
                (self.conversation_id,),
            ).fetchall()
        history = []
        for role, content in rows:
            # Strip turn-local citation markers only in the model's copy.
            content = LABEL.sub("", content or "")
            if content.strip():
                history.append(ChatMessage(role=role, content=content))
        return history

    def finish(self, message_id, question, answer, calls, citations, latency_ms, usage, error, trace):
        with connect(self.database) as db:
            db.execute("INSERT INTO messages(message_id,conversation_id,role,content) VALUES (?,?,'user',?)",
                       (uuid4().hex, self.conversation_id, question))
            db.execute(
                "INSERT INTO messages(message_id,conversation_id,role,content,tool_calls,citations,"
                "model_requested,model_returned,latency_ms,token_usage,error,agent_trace,missing_citations) "
                "VALUES (?,?, 'assistant',?,?,?,?,?,?,?,?,?,?)",
                (message_id, self.conversation_id, answer, json.dumps(calls, ensure_ascii=False),
                 json.dumps(citations, ensure_ascii=False), self.model, self.model_returned, latency_ms,
                 json.dumps(usage) if usage is not None else None, error, json.dumps(trace, ensure_ascii=False),
                 missing_citations(answer) if answer and not error else None),
            )
