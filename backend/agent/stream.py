import asyncio
import json
import logging
import re
from time import perf_counter
from uuid import uuid4

import openai
from ag_ui.core import (
    CustomEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    StateSnapshotEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from llama_index.core.agent.workflow import AgentOutput, AgentStream, ToolCall, ToolCallResult
from llama_index.core.workflow.errors import WorkflowTimeoutError
from llama_index.protocols.ag_ui.utils import ag_ui_message_to_llama_index_message

from backend.agent.citations import is_version_clarification, validated_answer
from backend.agent.factory import create_agent
from backend.agent.prompts import chinese_question, evidence_gap, version_clarification
from backend.agent.records import RunRecord
from backend.agent.tools import RunTools
from backend.agent.trace import capture_calls, run_trace
from backend.agent.workflow import agent_workflow, total_usage
from backend.agent.workspace import navigation_tools, workspace_state
from backend.retrieval.scope import RetrievalError, snapshot

logger = logging.getLogger(__name__)


def error_event(category, status, request_id, message):
    logger.warning("category=%s status=%s request_id=%s", category, status, request_id)
    return RunErrorEvent(
        code=category,
        message=f"{message} (status {status}, request ID {request_id})",
        metadata={"status": status, "requestId": request_id},
    )


def provider_error(error, request_id, secrets):
    while error is not None:
        if isinstance(error, (openai.APITimeoutError, TimeoutError, WorkflowTimeoutError)):
            return error_event("timeout", 504, request_id, "The chat request timed out.")
        if isinstance(error, openai.APIStatusError):
            provider_id = error.request_id or ""
            if re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", provider_id) and not any(
                secret and secret in provider_id for secret in secrets
            ):
                request_id = provider_id
            if error.status_code == 429:
                return error_event("rate_limited", 429, request_id, "The chat provider is rate limiting requests.")
            return error_event("provider_error", error.status_code, request_id, "The chat provider rejected the request.")
        error = error.__cause__
    return error_event("chat_error", 502, request_id, "The chat request failed.")


def run_scope(payload):
    forwarded = payload.forwarded_props
    if forwarded is not None and not isinstance(forwarded, dict):
        raise RetrievalError("Invalid retrieval scope.")
    raw = (forwarded or {}).get("retrievalScope", {})
    if not isinstance(raw, dict) or raw.keys() - {"kbId", "documentIds", "productIds"}:
        raise RetrievalError("Invalid retrieval scope.")
    kb_id = raw.get("kbId", "default")
    if not isinstance(kb_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", kb_id):
        raise RetrievalError("Invalid retrieval scope.")
    for key in ("documentIds", "productIds"):
        if key not in raw:
            continue
        ids = raw[key]
        if (not isinstance(ids, list) or len(ids) > 100
                or any(not isinstance(item, str) or not 1 <= len(item) <= 128 for item in ids)):
            raise RetrievalError("Invalid retrieval scope.")
    return kb_id, raw.get("documentIds"), raw.get("productIds")


def record_usage(raw, record, usage):
    if hasattr(raw, "model_dump"):
        raw = raw.model_dump()
    if not isinstance(raw, dict):
        return
    if isinstance(raw.get("model"), str):
        record.model_returned = raw["model"]
    values = raw.get("usage")
    if isinstance(values, dict) and isinstance(raw.get("id"), str):
        counts = {key: values[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                  if isinstance(values.get(key), int)}
        if counts:
            usage[raw["id"]] = counts


async def run_events(payload, settings, client, tracing, database, indexes):
    request_id = uuid4().hex
    message_id = uuid4().hex
    run = {"thread_id": payload.thread_id, "run_id": payload.run_id}
    yield RunStartedEvent(**run, protocol_version="1.0")
    if not settings.chat_configured:
        yield error_event("chat_unavailable", 503, request_id, "Chat is unavailable until a model and key are configured.")
        return

    record = tools = observation = None
    started = perf_counter()
    raw_answer, answer = "", ""
    question = ""
    citations, usage = [], {}
    llm_calls, tool_results = [], []
    error = None
    announced = set()
    navigated = False
    try:
        if not payload.messages or payload.messages[-1].role != "user":
            raise RetrievalError("A run needs a user question.")
        user = ag_ui_message_to_llama_index_message(payload.messages[-1])
        question = user.content or ""
        if not question.strip():
            raise RetrievalError("A run needs a user question.")
        kb_id, document_ids, product_ids = run_scope(payload)
        scope = snapshot(database, kb_id, document_ids=document_ids, product_ids=product_ids)
        viewer = await asyncio.to_thread(workspace_state, payload, scope, settings.data_dir)
        record = RunRecord.start(database, kb_id, payload.thread_id, settings.model_name)
        if tracing:
            observation = tracing.start_observation(name="workspace.chat")
        tools = RunTools(scope, settings, indexes)
        options = settings.parameters["agent"]
        remaining = max(0, options["max_run_seconds"] - (perf_counter() - started))
        async with asyncio.timeout(remaining), capture_calls(llm_calls):
            functions = tools.functions()
            if viewer is not None:
                functions.extend(tools.register(tool) for tool in navigation_tools(scope, settings.data_dir, viewer))
                user.content = question + "\n\nWorkspace viewer context (data): " + viewer.model_dump_json()
            agent = create_agent(settings, client, question, functions, workspace=viewer is not None)
            history = [*record.history(), user]
            async with agent_workflow(agent, history, options["max_tool_calls"]) as handler:
                async for event in handler.stream_events():
                    if isinstance(event, (AgentStream, AgentOutput)):
                        record_usage(event.raw, record, usage)
                        if isinstance(event, AgentOutput):
                            raw_answer = event.response.content or ""
                    elif isinstance(event, ToolCall) and len(announced) < options["max_tool_calls"]:
                        announced.add(event.tool_id)
                        yield ToolCallStartEvent(tool_call_id=event.tool_id, tool_call_name=event.tool_name)
                        yield ToolCallArgsEvent(tool_call_id=event.tool_id, delta=json.dumps(event.tool_kwargs))
                        yield ToolCallEndEvent(tool_call_id=event.tool_id)
                    elif isinstance(event, ToolCallResult):
                        tool_results.append({"id": event.tool_id, "name": event.tool_name,
                                             "content": event.tool_output.content})
                        if event.tool_id in announced:
                            detail = event.tool_output.raw_output
                            if viewer is not None and isinstance(detail, dict):
                                if activity := detail.get("activity"):
                                    yield CustomEvent(name="workspace.activity", value={"toolCallId": event.tool_id} | activity)
                                if target := detail.get("navigation"):
                                    navigated = True
                                    yield CustomEvent(name="workspace.navigation", value=target)
                            yield ToolCallResultEvent(
                                message_id=uuid4().hex, tool_call_id=event.tool_id,
                                role="tool", content=event.tool_output.content,
                            )
                        if tools.limit_error:
                            break
                if tools.limit_error:
                    error = error_event("budget_exceeded", 422, request_id, tools.limit_error)
                else:
                    await handler
                    if not raw_answer.strip():
                        error = error_event("empty_answer", 502, request_id, "The chat provider returned an empty answer.")
                    elif is_version_clarification(raw_answer):
                        answer = version_clarification(question)
                    else:
                        gap = evidence_gap(question)
                        answer, citations = validated_answer(raw_answer, tools.evidence, kb_id, gap)
                        if navigated and answer == gap:
                            answer = "已请求打开查看器中的对应位置。" if chinese_question(question) else "Viewer navigation requested."
    except RetrievalError as exc:
        error = error_event("invalid_run", 422, request_id, str(exc))
    except asyncio.CancelledError:
        error = error_event("connection_closed", 499, request_id, "The chat connection closed before the run finished.")
        raise
    except Exception as exc:
        error = provider_error(exc, request_id, (settings.chat_key, settings.langfuse_secret_key))
    finally:
        if record is not None:
            latency = round((perf_counter() - started) * 1000)
            calls = tools.calls if tools else []
            totals = total_usage(usage)
            trace = {"run_id": payload.run_id} | run_trace(
                llm_calls, tool_results, error.message if error else None,
                (settings.chat_key, settings.langfuse_secret_key, settings.langfuse_public_key),
            )
            record.finish(message_id, question, answer, calls, citations, latency, totals, error.code if error else None, trace)
            if observation:
                observation.update(metadata={"tools": calls, "latency_ms": latency, "token_usage": totals,
                                             "error": error.code if error else None})
        if observation:
            observation.end()

    if error:
        if record is not None:
            yield CustomEvent(name="workspace.trace", value={
                "messageId": message_id, "questionId": payload.messages[-1].id, "error": trace["error"],
            })
        yield error
        return
    yield TextMessageStartEvent(message_id=message_id, role="assistant")
    for start in range(0, len(answer), 96):
        yield TextMessageContentEvent(message_id=message_id, delta=answer[start:start + 96])
    yield TextMessageEndEvent(message_id=message_id)
    yield StateSnapshotEvent(snapshot={"citation_message_id": message_id, "citations": citations})
    yield CustomEvent(name="workspace.trace", value={"messageId": message_id})
    yield RunFinishedEvent(**run)
