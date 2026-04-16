"""
layer1_agents/us_market/analyzer/claude_engine.py
Claude AI 기반 미국 주식시장 분석 엔진
"""

from __future__ import annotations

import logging
from typing import Any

from shared.claude_client import ClaudeClient
from layer1_agents.us_market.prompts import (
    SYSTEM_PROMPT,
    DAILY_ANALYSIS_PROMPT,
    WEEKLY_ANALYSIS_PROMPT,
    MONTHLY_ANALYSIS_PROMPT,
    TELEGRAM_SUMMARY_PROMPT,
)

logger = logging.getLogger("agent.us_market.claude_engine")


class USMarketClaudeEngine:
    """Claude AI 기반 미국 주식시장 분석 엔진"""

    def __init__(self, client: ClaudeClient):
        self.client = client

    async def analyze_daily(self, market_data: str) -> dict[str, Any]:
        prompt = DAILY_ANALYSIS_PROMPT.format(market_data=market_data)
        logger.info(f"Claude 일간 미국시장 분석 호출 (프롬프트 길이: {len(prompt)}자)")
        result = await self._call_claude_json(prompt)
        logger.info(f"Claude 일간 분석 완료: {list(result.keys())}")
        return result

    async def analyze_weekly(self, market_data: str) -> dict[str, Any]:
        prompt = WEEKLY_ANALYSIS_PROMPT.format(market_data=market_data)
        logger.info("Claude 주간 미국시장 분석 호출")
        result = await self._call_claude_json(prompt)
        logger.info("Claude 주간 분석 완료")
        return result

    async def analyze_monthly(self, market_data: str) -> dict[str, Any]:
        prompt = MONTHLY_ANALYSIS_PROMPT.format(market_data=market_data)
        logger.info("Claude 월간 미국시장 분석 호출")
        result = await self._call_claude_json(prompt)
        logger.info("Claude 월간 분석 완료")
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
            "summary": ["미국 주식시장 분석 일시 오류", "데이터 수집은 정상 완료", "재시도 권장"],
            "market_phase": "unknown",
            "market_phase_reason": "분석 불가",
            "index_analysis": {"sp500": "N/A", "nasdaq": "N/A", "russell2000": "N/A"},
            "vix_analysis": "N/A",
            "sector_rotation": {
                "signal": "neutral",
                "top_sectors": [],
                "bottom_sectors": [],
                "interpretation": "분석 불가",
            },
            "mag7_analysis": "N/A",
            "credit_analysis": "N/A",
            "liquidity_conditions": "N/A",
            "key_risks": [],
            "investment_implications": [],
            "cross_agent_context": {
                "semiconductor": "N/A",
                "fx": "N/A",
                "macro": "N/A",
            },
            "sentiment": "neutral",
            "confidence": 0.1,
            "telegram_summary": "⚠️ 미국 시장 에이전트 분석 오류 — 데이터 수집은 완료",
        }
