import logging
from openai import AsyncOpenAI
from config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL

LLM_TIMEOUT = 60.0

logger = logging.getLogger("coc.llm")

_client: AsyncOpenAI | None = None
_cached_key: str = ""


def get_client() -> AsyncOpenAI:
    global _client, _cached_key
    import os
    current_key = os.getenv("DEEPSEEK_API_KEY", "")
    current_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    # Recreate client if config changed (e.g. after settings save)
    if _client is None or current_key != _cached_key:
        _client = AsyncOpenAI(
            api_key=current_key,
            base_url=current_url,
            timeout=LLM_TIMEOUT,
        )
        _cached_key = current_key
    return _client


async def chat_completion(
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.8,
    max_tokens: int = 2048,
    stream: bool = False,
    tools: list[dict] | None = None,
    timeout: float | None = None,
):
    client = get_client()
    import os
    params: dict = {
        "model": model or os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": stream,
    }
    if tools:
        params["tools"] = tools
    if timeout is not None:
        params["timeout"] = timeout
    logger.info("LLM request: model=%s, messages=%d, tools=%d, stream=%s, timeout=%s",
                params["model"], len(messages), len(tools or []), stream, timeout or LLM_TIMEOUT)
    logger.debug("Messages: %s", messages)
    response = await client.chat.completions.create(**params)

    # For thinking models: store reasoning_content so callers can pass it back
    msg = response.choices[0].message
    if hasattr(msg, "reasoning_content") and msg.reasoning_content:
        response._reasoning_content = msg.reasoning_content

    return response


async def chat_stream(
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.8,
    tools: list[dict] | None = None,
):
    client = get_client()
    import os
    params: dict = {
        "model": model or os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": 2048,
        "stream": True,
    }
    if tools:
        params["tools"] = tools

    logger.info("LLM stream: model=%s, messages=%d, tools=%d",
                params["model"], len(messages), len(tools or []))

    stream = await client.chat.completions.create(**params)

    tool_calls_data: dict = {}
    reasoning_content = ""

    async for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta

        # Capture reasoning_content from thinking models (e.g. deepseek-reasoner)
        if hasattr(delta, "reasoning_content") and delta.reasoning_content:
            reasoning_content += delta.reasoning_content

        if delta.content:
            yield {"type": "text", "content": delta.content}

        if delta.tool_calls:
            for tc in delta.tool_calls:
                idx = tc.index
                if idx not in tool_calls_data:
                    tool_calls_data[idx] = {
                        "id": "",
                        "function": {"name": "", "arguments": ""},
                    }
                if tc.id:
                    tool_calls_data[idx]["id"] = tc.id
                if tc.function and tc.function.name:
                    tool_calls_data[idx]["function"]["name"] = tc.function.name
                if tc.function and tc.function.arguments:
                    tool_calls_data[idx]["function"]["arguments"] += tc.function.arguments

    if tool_calls_data:
        yield {
            "type": "tool_calls",
            "calls": [tool_calls_data[i] for i in sorted(tool_calls_data)],
        }

    if reasoning_content:
        yield {"type": "reasoning", "content": reasoning_content}
