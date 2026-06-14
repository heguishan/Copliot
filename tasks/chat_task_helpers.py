from typing import Dict, List


def build_context_messages(contexts: List[Dict], query: str, context_number: int) -> List[Dict]:
    messages = []
    for item in contexts or []:
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content:
            messages.append({"role": role, "content": content})

    current = {"role": "user", "content": query}
    if query and (not messages or messages[-1] != current):
        messages.append(current)

    try:
        limit = int(context_number)
    except (TypeError, ValueError):
        limit = 0
    if limit <= 0:
        return [current] if query else []
    return messages[-limit:]


def model_failure_message(error: Exception) -> str:
    return f"模型调用失败：{error}"
