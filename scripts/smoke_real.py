#!/usr/bin/env python3
"""One real structured call to verify AgentScope + DeepSeek wiring.

The key is resolved externally (see backend/app/config.py). This script does
not write a session or persist any credential.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import BaseModel, Field

from backend.app.config import Settings, resolve_api_key
from backend.app.core.agents import AgentScopeRuntime, ModelError, ModelUnavailable


class SmokeResult(BaseModel):
    ok: bool = Field(description="模型是否正常工作")
    title: str = Field(description="为一个雾港悬疑故事起的书名")
    note: str = Field(description="一句简短说明")


async def main() -> int:
    info = resolve_api_key()
    print(f"key: available={info.available} source={info.source}")
    if not info.available:
        print("SKIP: no external DeepSeek key found.")
        return 0
    settings = Settings.from_env()
    settings.key_info = info
    runtime = AgentScopeRuntime(settings)
    try:
        result = await runtime.structured(
            system_prompt="你是出版社编辑，只返回结构化结果。",
            user_prompt="为一个发生在雾港的悬疑小说起一个书名，并确认模型工作正常。",
            schema=SmokeResult,
            purpose="真实模型冒烟",
            temperature=0.3,
            max_tokens=800,
            timeout=180,
        )
    except (ModelError, ModelUnavailable) as exc:
        print(f"FAIL: {exc}")
        return 1
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
