"""One fixed hybrid retrieval and one tool-free completion on the experimental index."""
import asyncio
from time import perf_counter
from uuid import uuid4

from fastapi import APIRouter, Request
from llama_index.core.llms import ChatMessage
from pydantic import BaseModel

from backend.agent.citations import missing_citations, validated_answer
from backend.agent.factory import create_llm
from backend.agent.records import RunRecord
from backend.agent.stream import provider_error, record_usage
from backend.agent.tools import RunTools
from backend.agent.trace import capture_calls, run_trace
from backend.agent.workflow import total_usage
from backend.retrieval.scope import snapshot

router = APIRouter()
RULES = """Answer concisely in the user's language.
Cite every fact with its evidence label, like [E1]. Use only labels you were given.
If the documents do not contain the answer, say so. Never use information about a different product or model as the answer."""


class Trial(BaseModel):
    question: str
    thread: str


@router.post("/eval/top5")
async def top5(trial: Trial, request: Request):
    state = request.app.state
    settings = state.settings
    kb = "default"
    start = perf_counter()
    record = RunRecord.start(state.database, kb, trial.thread, settings.model_name)
    mid = uuid4().hex
    calls, results, usage = [], [], {}
    raw, answer, citations, error = "", "", [], None
    try:
        async with asyncio.timeout(settings.parameters["agent"]["max_run_seconds"]):
            tools = RunTools(snapshot(state.database, kb), settings, state.ingestion.indexes)
            context, evidence = await asyncio.to_thread(tools.search, trial.question, None, 5)
            results.append({"name": "fixed hybrid retrieval", "content": context})
            messages = [ChatMessage(role="system", content=RULES),
                        ChatMessage(role="user", content=context + "\n\n" + trial.question)]
            async with capture_calls(calls):
                stream = await create_llm(settings, state.chat_client, streaming=True).astream_chat(messages)
                async for frame in stream:
                    raw += frame.delta or ""
                    record_usage(frame.raw, record, usage)
            if not raw.strip():
                raise ValueError("Empty answer")
            answer, citations = validated_answer(raw, evidence, kb)
    except Exception as exc:
        error = provider_error(exc, mid, (settings.chat_key,)).code
    latency = round((perf_counter() - start)*1000)
    trace = run_trace(calls, results, error, (settings.chat_key, settings.langfuse_secret_key))
    totals = total_usage(usage)
    record.finish(mid, trial.question, answer, [], citations, latency, totals, error, trace)
    return {"run_id": mid, "message_id": mid, "raw_answer": raw, "answer": answer, "citations": citations,
            "missing_citations": missing_citations(answer) if answer else None, "tool_calls": [],
            "fixed_retrievals": len(results), "usage": totals, "backend_latency_ms": latency, "error": error,
            "model": record.model_returned, "trace": trace}
