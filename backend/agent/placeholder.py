from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openrouter import OpenRouter


def double(value: int) -> int:
    """Double an integer."""
    return 2 * value


def create_agent(settings, client):
    config = settings.parameters["agent"]
    llm = OpenRouter(
        model=settings.model_name,
        api_key=settings.chat_key,
        temperature=config["temperature"],
        timeout=config["max_run_seconds"],
        max_retries=0,
        is_function_calling_model=True,
        async_http_client=client,
    )
    return FunctionAgent(
        llm=llm,
        tools=[double],
        streaming=True,
        timeout=config["max_run_seconds"],
        system_prompt="You are a workspace assistant. Use the double tool when asked to double an integer. "
                      "Respond in the user's language.",
    )
