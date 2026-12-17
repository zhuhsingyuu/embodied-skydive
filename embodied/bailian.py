"""Aliyun Model Studio, Beijing workspace. No credentials in files or request traces."""

import json
import os
import re
import time

import httpx
from skydive_agent.config import LLMConfig
from skydive_agent.llm import LLMCallResult, UnifiedDualModeLLM

from .budget import Budget

MODEL = "deepseek-v4.1-flash-1214"


class Bailian(UnifiedDualModeLLM):
    def __init__(
        self, *, client=None, key=None, base=None, max_requests=None, budget=None
    ):
        base = (base or os.getenv("BAILIAN_BASE_URL", "")).rstrip("/")
        if not re.fullmatch(
            r"https://[a-z0-9-]+\.cn-beijing\.maas\.aliyuncs\.com/compatible-mode/v1",
            base,
        ):
            raise ValueError("Expected BAILIAN_BASE_URL for a Beijing workspace")
        key = key or os.getenv("DASHSCOPE_API_KEY")
        if not key:
            raise ValueError("Set DASHSCOPE_API_KEY on the experiment machine")
        cfg = LLMConfig(model=MODEL, base_url=base, api_key_value=key)
        super().__init__(
            cfg, http_client=client or httpx.AsyncClient(timeout=60, trust_env=False)
        )
        self._owns_client = client is None
        self.requests = 0
        self.max_requests = max_requests
        self.budget = budget or Budget()

    async def _generate(self, messages, reflect):
        if self.max_requests is not None and self.requests >= self.max_requests:
            raise RuntimeError("API request budget exhausted")
        payload = dict(
            model=MODEL,
            messages=messages,
            stream=True,
            stream_options={"include_usage": True},
            max_tokens=1024 if reflect else 128,
            enable_thinking=reflect,
        )
        if reflect:
            payload["reasoning_effort"] = "low"
        self.last_usage = {}
        self.last_ttft_ms = None
        start = time.monotonic()
        self.requests += 1
        ticket = self.budget.reserve(MODEL, "check" if reflect else "act")
        async with self._client.stream(
            "POST",
            self._endpoint(),
            headers=self._headers(),
            json=payload,
            follow_redirects=False,
        ) as res:
            if res.status_code != 200:
                raise RuntimeError(
                    f"Bailian HTTP {res.status_code}. No response body logged."
                )
            async for line in res.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if raw == "[DONE]":
                    break
                evt = json.loads(raw)
                if evt.get("error"):
                    raise RuntimeError("Bailian stream error")
                if evt.get("usage"):
                    self.last_usage = evt["usage"]
                for choice in evt.get("choices", []):
                    delta = choice.get("delta", {}).get("content")
                    if delta:
                        if self.last_ttft_ms is None:
                            self.last_ttft_ms = 1000 * (time.monotonic() - start)
                        yield delta
        self.budget.settle(ticket, self.last_usage)

    async def stream_fast_action(self, messages):
        async for part in self._generate(messages, False):
            yield part

    async def reflect_low_thinking(self, messages):
        content = "".join([part async for part in self._generate(messages, True)])
        return LLMCallResult(content=content, usage=self.last_usage)
