from contextlib import asynccontextmanager


@asynccontextmanager
async def agent_workflow(agent, history, max_tool_calls):
    handler = agent.run(chat_history=history, max_iterations=max_tool_calls + 2)
    try:
        yield handler
    finally:
        if not handler.is_done():
            await handler.cancel_run()


def total_usage(usage):
    return {key: sum(item.get(key, 0) for item in usage.values())
            for key in {key for item in usage.values() for key in item}} or None
