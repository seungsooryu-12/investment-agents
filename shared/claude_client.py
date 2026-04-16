"""
shared/claude_client.py
Anthropic Claude API 비동기 래퍼.

사용 예:
    from shared.claude_client import ClaudeClient

    client = ClaudeClient()
    result = await client.complete(prompt="반도체 섹터 분석...")
    result = await client.complete(
        system="너는 투자 분석가다.",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=4096,
    )
"""

from __future__ import annotations

import asyncio
import json
import traceback
from typing import Any, Optional

import anthropic
from dotenv import load_dotenv

from shared.utils import get_logger, require_env

load_dotenv()

logger = get_logger("claude_client")

# 기본 모델 — CLAUDE.md 또는 .env 에서 override 가능
DEFAULT_MODEL     = "claude-opus-4-5"
DEFAULT_MAX_TOKENS = 8192
DEFAULT_TEMPERATURE = 0.3


class ClaudeClient:
    """
    Anthropic Claude API 비동기 래퍼.
    에이전트 분석 루프에서 공통으로 사용한다.
    """

    def __init__(
        self,
        model: Optional[str] = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        temperature: float = DEFAULT_TEMPERATURE,
    ) -> None:
        self.model       = model or DEFAULT_MODEL
        self.max_tokens  = max_tokens
        self.temperature = temperature
        self._client     = anthropic.AsyncAnthropic(api_key=require_env("ANTHROPIC_API_KEY"))
        logger.info(f"ClaudeClient 초기화 완료 — model={self.model}")

    # ──────────────────────────────────────────────
    # 핵심 메서드
    # ──────────────────────────────────────────────

    async def complete(
        self,
        prompt: Optional[str] = None,
        *,
        system: str = "",
        messages: Optional[list[dict]] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        model: Optional[str] = None,
    ) -> str:
        """
        Claude 에 메시지를 전송하고 응답 텍스트를 반환한다.

        Args:
            prompt:      단순 사용자 텍스트 (messages 가 None 일 때 자동 래핑)
            system:      시스템 프롬프트
            messages:    [{"role": "user"|"assistant", "content": str}] 형식
            max_tokens:  최대 출력 토큰 (기본: self.max_tokens)
            temperature: 샘플링 온도 (기본: self.temperature)
            model:       모델명 (기본: self.model)

        Returns:
            str: Claude 응답 텍스트
        """
        if messages is None:
            if prompt is None:
                raise ValueError("prompt 또는 messages 중 하나는 필수입니다.")
            messages = [{"role": "user", "content": prompt}]

        params: dict[str, Any] = {
            "model":      model or self.model,
            "max_tokens": max_tokens or self.max_tokens,
            "messages":   messages,
        }
        if system:
            params["system"] = system
        if temperature is not None:
            params["temperature"] = temperature
        else:
            params["temperature"] = self.temperature

        try:
            response = await self._client.messages.create(**params)
            text = response.content[0].text
            logger.debug(
                f"Claude 응답 완료 — "
                f"input_tokens={response.usage.input_tokens}, "
                f"output_tokens={response.usage.output_tokens}"
            )
            return text
        except anthropic.RateLimitError:
            logger.warning("Claude API Rate Limit — 60초 대기 후 재시도")
            await asyncio.sleep(60)
            response = await self._client.messages.create(**params)
            return response.content[0].text
        except anthropic.APIError as e:
            logger.error(f"Claude API 오류: {e}\n{traceback.format_exc()}")
            raise

    async def complete_json(
        self,
        prompt: Optional[str] = None,
        *,
        system: str = "",
        messages: Optional[list[dict]] = None,
        max_tokens: Optional[int] = None,
        schema_hint: str = "",
    ) -> dict:
        """
        JSON 응답을 기대하는 경우에 사용한다.
        Claude 에게 JSON only 로 응답하도록 시스템 프롬프트를 보강한 뒤
        파싱해서 dict 로 반환한다.

        Args:
            schema_hint: JSON 스키마 예시나 설명 (시스템 프롬프트에 추가됨)
        """
        json_system = (
            "당신은 투자 분석 AI입니다. "
            "반드시 순수 JSON 형식으로만 응답하세요. "
            "코드 블록(```json```)이나 설명 텍스트 없이 JSON 객체만 출력하세요.\n"
        )
        if schema_hint:
            json_system += f"\n기대 스키마 힌트:\n{schema_hint}"
        if system:
            json_system = system + "\n\n" + json_system

        raw = await self.complete(
            prompt=prompt,
            system=json_system,
            messages=messages,
            max_tokens=max_tokens,
        )

        # JSON 추출 (```json ... ``` 블록 방어)
        text = raw.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])

        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            logger.error(f"JSON 파싱 실패: {e}\n원문:\n{raw[:500]}")
            raise

    # ──────────────────────────────────────────────
    # 배치 처리
    # ──────────────────────────────────────────────

    async def batch_complete(
        self,
        prompts: list[str],
        system: str = "",
        max_concurrency: int = 3,
    ) -> list[str]:
        """
        여러 프롬프트를 병렬로 처리한다.
        max_concurrency 로 동시 요청 수를 제한한다.
        """
        semaphore = asyncio.Semaphore(max_concurrency)

        async def _one(p: str) -> str:
            async with semaphore:
                return await self.complete(p, system=system)

        return await asyncio.gather(*[_one(p) for p in prompts])
