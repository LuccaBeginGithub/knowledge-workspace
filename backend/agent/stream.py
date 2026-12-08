import json
import logging
import re
from uuid import uuid4

import openai
from ag_ui.core import (
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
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

from backend.agent.placeholder import create_agent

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


async def run_events(payload, settings, client, tracing):
    request_id = uuid4().hex
    run = {"thread_id": payload.thread_id, "run_id": payload.run_id}
    yield RunStartedEvent(**run, protocol_version="1.0")
    if not settings.chat_configured:
        yield error_event("chat_unavailable", 503, request_id, "Chat is unavailable until a model and key are configured.")
        return

    handler = None
    observation = tracing.start_observation(name="workspace.chat") if tracing else None
    message_id = None
    final_text = ""
    try:
        history = [
            ag_ui_message_to_llama_index_message(message)
            for message in payload.messages
            if message.role in {"user", "assistant", "tool"}
        ]
        agent = create_agent(settings, client)
        handler = agent.run(chat_history=history, max_iterations=settings.parameters["agent"]["max_tool_calls"])
        async for event in handler.stream_events():
            if isinstance(event, AgentStream) and event.delta:
                if message_id is None:
                    message_id = uuid4().hex
                    yield TextMessageStartEvent(message_id=message_id, role="assistant")
                yield TextMessageContentEvent(message_id=message_id, delta=event.delta)
            elif isinstance(event, AgentOutput):
                final_text = event.response.content or ""
                if message_id is None and final_text.strip():
                    message_id = uuid4().hex
                    yield TextMessageStartEvent(message_id=message_id, role="assistant")
                    yield TextMessageContentEvent(message_id=message_id, delta=final_text)
                if message_id is not None:
                    yield TextMessageEndEvent(message_id=message_id)
                    message_id = None
            elif isinstance(event, ToolCall):
                yield ToolCallStartEvent(tool_call_id=event.tool_id, tool_call_name=event.tool_name)
                yield ToolCallArgsEvent(tool_call_id=event.tool_id, delta=json.dumps(event.tool_kwargs))
                yield ToolCallEndEvent(tool_call_id=event.tool_id)
            elif isinstance(event, ToolCallResult):
                yield ToolCallResultEvent(
                    message_id=uuid4().hex, tool_call_id=event.tool_id, role="tool", content=event.tool_output.content,
                )
        await handler
        if not final_text.strip():
            yield error_event("empty_answer", 502, request_id, "The chat provider returned an empty answer.")
            return
        yield RunFinishedEvent(**run)
    except Exception as error:
        if message_id is not None:
            yield TextMessageEndEvent(message_id=message_id)
        yield provider_error(error, request_id, (settings.chat_key, settings.langfuse_secret_key))
    finally:
        if handler is not None and not handler.is_done():
            await handler.cancel_run()
        if observation is not None:
            observation.end()
