"""The CRM assistant, getting its tools from the MCP server instead of the TOOLS dict."""

import asyncio
import json
import os
import sys
from collections.abc import Callable
from typing import Any

from anthropic import AsyncAnthropic
from dotenv import load_dotenv
from mcp import Client, StdioServerParameters

from mock_crm.agent.loop import MAX_ROUNDS, MODEL, SYSTEM, ask_human, refuse

ALLOW_WRITES = os.environ.get("CRM_ALLOW_WRITES") == "1"


def to_claude_tool(tool) -> dict:
    """An MCP tool definition, in the shape the Claude API expects."""
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": tool.input_schema,
    }


def is_write(tool) -> bool:
    """True unless the server marks the tool read-only. No annotations counts as a write."""
    return not (tool.annotations and tool.annotations.read_only_hint)


async def run_mcp_agent(
    question: str, *, allow_writes: bool, approve: Callable[[str], bool] = ask_human
) -> str:
    """Answer one question with the MCP server's tools, asking before any change."""
    env = {
        "CRM_API_KEY": os.environ.get("CRM_API_KEY", ""),
        "CRM_USER_TOKEN": os.environ.get("CRM_USER_TOKEN", ""),
        "CRM_URL": os.environ.get("CRM_URL", "http://127.0.0.1:8000"),
    }
    if allow_writes:
        env["CRM_ALLOW_WRITES"] = "1"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mock_crm.mcp_server"],
        env=env,
    )
    llm = AsyncAnthropic()
    async with Client(params) as mcp:
        mcp_tools = (await mcp.list_tools()).tools
        tools = [to_claude_tool(t) for t in mcp_tools]
        writes = {t.name: is_write(t) for t in mcp_tools}

        messages: list[Any] = [{"role": "user", "content": question}]
        for round_number in range(1, MAX_ROUNDS + 1):
            response = await llm.messages.create(
                model=MODEL,
                max_tokens=1024,
                system=SYSTEM,
                tools=tools,
                messages=messages,
            )
            if response.stop_reason != "tool_use":
                return "".join(b.text for b in response.content if b.type == "text")
            messages.append({"role": "assistant", "content": response.content})

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                print(f"[round {round_number}] -> {block.name} {block.input}")
                if writes.get(block.name, True) and not approve(
                    f"{block.name} {json.dumps(block.input)}"
                ):
                    results.append(
                        refuse(
                            block,
                            "Not done: the user was shown this change and chose not to approve it.",
                        )
                    )
                    continue
                result = await mcp.call_tool(block.name, block.input)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result.content[0].text,
                        "is_error": result.is_error,
                    }
                )
            messages.append({"role": "user", "content": results})
        return "Sorry, that took too many steps. Please try a simpler question."


async def main() -> None:
    load_dotenv()
    print(
        f"CRM assistant over MCP (writes {'ENABLED' if ALLOW_WRITES else 'disabled'}). Empty line to quit."
    )
    while True:
        question = input("\nYou: ").strip()
        if not question:
            break
        print("Assistant:", await run_mcp_agent(question, allow_writes=ALLOW_WRITES))


if __name__ == "__main__":
    asyncio.run(main())
