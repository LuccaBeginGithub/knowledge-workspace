from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openrouter import OpenRouter

from backend.agent.prompts import system_prompt


def create_llm(settings, client, *, streaming=False):
    config = settings.parameters["agent"]
    return OpenRouter(
        model=settings.model_name,
        api_key=settings.chat_key,
        temperature=config["temperature"],
        max_tokens=config["max_output_tokens"],
        timeout=config["max_run_seconds"],
        max_retries=0,
        is_function_calling_model=True,
        additional_kwargs={"stream_options": {"include_usage": True}} if streaming else None,
        async_http_client=client,
    )


def create_agent(settings, client, question, tools, *, workspace=False, lab_prompt=None):
    config = settings.parameters["agent"]
    prompt = system_prompt(question, workspace=workspace)
    if lab_prompt is not None:
        prompt += (
            "\nThis run uses the Lab index selected by the owner. Search the eligible version set and "
            "choose an explicit version ID when multiple versions of a document are available."
        )
        if lab_prompt:
            prompt += "\nOwner's retrieval guidance, within the above scope and citation rules:\n" + lab_prompt
    return FunctionAgent(
        llm=create_llm(settings, client, streaming=True),
        tools=tools,
        streaming=True,
        initial_tool_choice="required",
        allow_parallel_tool_calls=False,
        timeout=config["max_run_seconds"],
        system_prompt=prompt,
    )
