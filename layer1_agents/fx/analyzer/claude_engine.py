"""
layer1_agents/fx/analyzer/claude_engine.py
Claude AI 기반 환율 분석 엔진
"""
from __future__ import annotations

import json
import logging
from typing import Any

from shared.claude_client import ClaudeClient
from layer1_agents.fx.prompts import (
    SYSTEM_PROMPT,
    DAILY_ANALYSIS_PROMPT,
    WEEKLY_ANALYSIS_PROMPT,
    TELEGRAM_SUMMARY_PROMPT,
)

logger = logging.getLogger("agent.fx.claude_engine")


class FXClaudeEngine:

    def __init__(self, client: ClaudeClient):
        self.client = client

    async def analyze_daily(self, market_data: str, validation_data: str = "") -> dict[str, Any]:
        prompt = DAILY_ANALYSIS_PROMPT.format(
            market_data=market_data,
            validation_data=validation_data,
        )
        logger.info(f"Claude 일간 환율 분석 호출 (프롬프트 길이: {len(prompt)}자)")
        result = await self._call_claude_json(prompt)
        logger.info(f"Claude 일간 환율 분석 완료: {list(result.keys())}")
        return result

    async def analyze_weekly(self, market_data: str) -> dict[str, Any]:
        prompt = WEEKLY_ANALYSIS_PROMPT.format(market_data=market_data)
        logger.info("Claude 주간 환율 분석 호출")
        result = await self._call_claude_json(prompt)
        logger.info("Claude 주간 환율 분석 완료")
        return result

    async def generate_telegram_summary(self, analysis_text: str) -> str:
        prompt = TELEGRAM_SUMMARY_PROMPT.format(analysis_text=analysis_text)
        return await self.client.complete(
            prompt=prompt,
            system=SYSTEM_PROMPT,
            max_tokens=1000,
        )

    async def _call_claude_json(self, prompt: str) -> dict[str, Any]:
        try:
            return await self.client.complete_json(
                prompt=prompt,
                system=SYSTEM_PROMPT,
                max_tokens=4000,
            )
        except Exception as e:
            logger.error(f"Claude 분석 실패: {e}")
            return self._fallback_analysis()

    @staticmethod
    def _fallback_analysis() -> dict[str, Any]:
        return {
            "summary": ["환율 분석 일시 오류", "데이터 수집은 정상 완료", "재시도 권장"],
            "usd_krw_outlook": "분석 불가",
            "dxy_analysis": "분석 불가",
            "key_currencies": [],
            "anomalies": [],
            "macro_events": [],
            "risks": [],
            "investment_implications": [],
            "sentiment": "neutral",
            "confidence": 0.1,
            "telegram_summary": "⚠️ FX 에이전트 분석 오류 — 데이터 수집은 완료",
        }
