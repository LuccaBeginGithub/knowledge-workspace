from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openrouter import OpenRouter

from backend.agent.prompts import system_prompt


def create_agent(settings, client, question, tools, *, workspace=False):
    config = settings.parameters["agent"]
    llm = OpenRouter(
        model=settings.model_name,
        api_key=settings.chat_key,
        temperature=config["temperature"],
        max_tokens=config["max_output_tokens"],
        timeout=config["max_run_seconds"],
        max_retries=0,
        is_function_calling_model=True,
        additional_kwargs={"stream_options": {"include_usage": True}},
        async_http_client=client,
    )
    return FunctionAgent(
        llm=llm,
        tools=tools,
        streaming=True,
        initial_tool_choice="required",
        allow_parallel_tool_calls=False,
        timeout=config["max_run_seconds"],
        system_prompt=system_prompt(question, workspace=workspace),
    )
