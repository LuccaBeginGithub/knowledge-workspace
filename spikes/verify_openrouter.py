from pathlib import Path

from dotenv import dotenv_values
from llama_index.core.base.llms.types import ToolCallBlock
from llama_index.core.tools import FunctionTool
from llama_index.llms.openrouter import OpenRouter


def double(value: int) -> int:
    """Double the given integer."""
    return 2 * value


def verify():
    settings = dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
    model, key = settings.get("MODEL_NAME"), settings.get("OPENROUTER_API_KEY")
    if not model or not key:
        print("missing OpenRouter settings")
        return 2

    print("model:", model, flush=True)
    llm = OpenRouter(model=model, api_key=key, is_function_calling_model=True, max_retries=0,
                     max_tokens=256, temperature=0, timeout=45)
    tool = FunctionTool.from_defaults(fn=double)
    frames = 0
    argument_lengths = []
    last = None
    try:
        for response in llm.stream_chat_with_tools(
            [tool], user_msg="Call the double tool with value 21 exactly once.", tool_required=True,
        ):
            frames += 1
            blocks = [block for block in response.message.blocks if isinstance(block, ToolCallBlock)]
            if blocks:
                last = response
                size = len(str(blocks[0].tool_kwargs or ""))
                if not argument_lengths or size != argument_lengths[-1]:
                    argument_lengths.append(size)
    except Exception as error:
        causes = []
        cause = error.__cause__
        while cause:
            causes.append((type(cause).__name__, getattr(cause, "errno", None)))
            cause = cause.__cause__
        print("stream error:", type(error).__name__, "status:", getattr(error, "status_code", None),
              "request_id:", getattr(error, "request_id", None), "frames:", frames, "causes:", causes)
        return 1

    calls = llm.get_tool_calls_from_response(last, error_on_no_tool_call=False) if last else []
    print("stream frames:", frames, "assembled argument lengths:", argument_lengths, "tool calls:", len(calls))
    if len(calls) != 1 or calls[0].tool_name != "double" or calls[0].tool_kwargs != {"value": 21}:
        print("tool name or arguments did not match the fixture")
        return 1
    result = tool.call(**calls[0].tool_kwargs).raw_output
    print("verified call:", calls[0].tool_name, calls[0].tool_kwargs, "result:", result)
    return 0 if result == 42 else 1


if __name__ == "__main__":
    raise SystemExit(verify())
