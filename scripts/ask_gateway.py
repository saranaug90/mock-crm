"""Ask a question through the Kong AI gateway. Kong picks the model and holds the provider key.

Usage: uv run python scripts/ask_gateway.py <task> "<question>"
"""

import os
import sys

import httpx

GATEWAY_URL = "http://127.0.0.1:8000"
ROUTES = {"triage": "/llm/fast", "summary": "/llm/fast"}


def pick_route(task: str) -> str:
    """Cheap, fast model for simple tasks; the stronger model for everything else."""
    return ROUTES.get(task, "/llm/smart")


def ask(task: str, question: str, key: str) -> dict:
    response = httpx.post(
        GATEWAY_URL + pick_route(task),
        json={"messages": [{"role": "user", "content": question}]},
        headers={"X-API-Key": key},
        timeout=60.0,
    )
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError:
        raise SystemExit(
            f"Gateway said {response.status_code}: {response.text}"
        ) from None
    return response.json()


def main() -> None:
    key = os.environ.get("GATEWAY_KEY")
    if not key:
        raise SystemExit("Set GATEWAY_KEY to your Kong consumer key")
    task, question = sys.argv[1], sys.argv[2]
    answer = ask(task, question, key)
    usage = answer["usage"]
    print(f"[{answer['model']}] {answer['choices'][0]['message']['content']}")
    print(f"tokens: {usage['prompt_tokens']} in, {usage['completion_tokens']} out")


if __name__ == "__main__":
    main()
