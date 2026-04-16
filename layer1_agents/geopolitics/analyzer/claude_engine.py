"""
layer1_agents/geopolitics/analyzer/claude_engine.py
Claude AI 기반 지정학 분석 엔진
"""
from __future__ import annotations

import logging
from typing import Any

from shared.claude_client import ClaudeClient
from layer1_agents.geopolitics.prompts import (
    SYSTEM_PROMPT,
    DAILY_ANALYSIS_PROMPT,
    WEEKLY_ANALYSIS_PROMPT,
    MONTHLY_ANALYSIS_PROMPT,
    RISK_SCORE_PROMPT,
)

logger = logging.getLogger("agent.geopolitics.claude_engine")


class GeopoliticsClaudeEngine:
    """Claude AI 기반 지정학 분석 엔진"""

    def __init__(self, client: ClaudeClient):
        self.client = client

    # ──────────────────────────────────────────────
    # 공개 분석 메서드
    # ──────────────────────────────────────────────

    async def analyze_daily(
        self,
        news_digest: str,
        market_snapshot: str,
        gdelt_summary: str,
    ) -> dict[str, Any]:
        prompt = DAILY_ANALYSIS_PROMPT.format(
            news_digest=news_digest,
            market_snapshot=market_snapshot,
            gdelt_summary=gdelt_summary,
        )
        logger.info(f"Claude 지정학 일간 분석 호출 (프롬프트 길이: {len(prompt)}자)")
        result = await self._call_claude_json(prompt, max_tokens=5000)
        logger.info(f"Claude 지정학 일간 분석 완료: {list(result.keys())}")
        return result

    async def analyze_weekly(
        self,
        news_digest: str,
        market_snapshot: str,
        gdelt_summary: str,
    ) -> dict[str, Any]:
        prompt = WEEKLY_ANALYSIS_PROMPT.format(
            news_digest=news_digest,
            market_snapshot=market_snapshot,
            gdelt_summary=gdelt_summary,
        )
        logger.info("Claude 지정학 주간 분석 호출")
        result = await self._call_claude_json(prompt, max_tokens=5000)
        logger.info("Claude 지정학 주간 분석 완료")
        return result

    async def analyze_monthly(
        self,
        news_digest: str,
        market_snapshot: str,
        gdelt_summary: str,
    ) -> dict[str, Any]:
        prompt = MONTHLY_ANALYSIS_PROMPT.format(
            news_digest=news_digest,
            market_snapshot=market_snapshot,
            gdelt_summary=gdelt_summary,
        )
        logger.info("Claude 지정학 월간 분석 호출")
        result = await self._call_claude_json(prompt, max_tokens=6000)
        logger.info("Claude 지정학 월간 분석 완료")
        return result

    async def score_risks(self, region_data: str) -> dict[str, Any]:
        """지역별 리스크 점수 정량화"""
        prompt = RISK_SCORE_PROMPT.format(region_data=region_data)
        try:
            return await self._call_claude_json(prompt, max_tokens=1500)
        except Exception as e:
            logger.warning(f"리스크 점수 분석 실패: {e}")
            return self._fallback_risk_scores()

    # ──────────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────────

    async def _call_claude_json(
        self, prompt: str, max_tokens: int = 5000
    ) -> dict[str, Any]:
        try:
            return await self.client.complete_json(
                prompt=prompt,
                system=SYSTEM_PROMPT,
                max_tokens=max_tokens,
            )
        except Exception as e:
            logger.error(f"Claude 분석 실패: {e}")
            return self._fallback_analysis()

    # ──────────────────────────────────────────────
    # 폴백 (오류 시 기본값)
    # ──────────────────────────────────────────────

    @staticmethod
    def _fallback_analysis() -> dict[str, Any]:
        return {
            "summary": [
                "지정학 분석 일시 오류",
                "데이터 수집은 정상 완료",
                "재시도 권장",
            ],
            "overall_risk_level":  5,
            "risk_trend":          "유지",
            "regional_risks":      [],
            "market_signals":      [],
            "scenario": {
                "base": "분석 불가",
                "bull": "분석 불가",
                "bear": "분석 불가",
            },
            "investment_implications": [],
            "korea_impact": {
                "kospi_outlook": "분석 불가",
                "krw_outlook":   "분석 불가",
                "key_sectors":   [],
                "risk_level":    5,
            },
            "watchlist":  [],
            "risks":      [],
            "sentiment":  "neutral",
            "confidence": 0.1,
            "telegram_summary": "⚠️ 지정학 에이전트 분석 오류 — 데이터 수집은 완료",
        }

    @staticmethod
    def _fallback_risk_scores() -> dict[str, Any]:
        default = {"score": 5, "reasoning": "분석 불가"}
        return {
            "us_china":          default,
            "taiwan":            default,
            "middle_east":       default,
            "korean_peninsula":  default,
            "russia_ukraine":    default,
            "overall":           default,
        }
