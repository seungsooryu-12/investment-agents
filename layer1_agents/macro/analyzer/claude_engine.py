"""
layer1_agents/macro/analyzer/claude_engine.py

거시경제 에이전트 전용 Claude API 호출 엔진.

역할:
    - 일간/주간/월간 분석 프롬프트 선택 및 호출
    - 응답 JSON 파싱 및 AgentReport 조립
    - 실패 시 폴백 리포트 생성
    - 데이터 품질 사전 체크 (선택적)
"""

from __future__ import annotations

import json
import traceback
from typing import Any, Optional

from shared.claude_client import ClaudeClient
from shared.schema import (
    AgentReport,
    InvestmentIdea,
    KeySignal,
    MarketOutlook,
    ReportType,
    Sentiment,
)
from shared.utils import get_logger, now_iso, period_label, today_str

from layer1_agents.macro.prompts import (
    DAILY_ANALYSIS_PROMPT,
    MONTHLY_ANALYSIS_PROMPT,
    SYSTEM_PROMPT,
    WEEKLY_ANALYSIS_PROMPT,
)

logger = get_logger("macro.analyzer.claude_engine")

AGENT_ID = "macro"


class MacroClaudeEngine:
    """거시경제 분석용 Claude API 엔진"""

    def __init__(self, client: Optional[ClaudeClient] = None) -> None:
        self._client = client or ClaudeClient()

    # ──────────────────────────────────────────
    # 퍼블릭: 리포트 타입별 분석
    # ──────────────────────────────────────────

    async def analyze(
        self,
        raw_data: dict[str, Any],
        report_type: str = "daily",
    ) -> AgentReport:
        """
        raw_data 를 Claude 로 분석하여 AgentReport 반환.

        Args:
            raw_data:    fetch_all() 결과물
            report_type: daily | weekly | monthly
        """
        date_str = raw_data.get("meta", {}).get("fetch_date", today_str())
        logger.info(f"Claude 분석 시작 — type={report_type}, date={date_str}")

        # ── 프롬프트 선택 ──────────────────────
        prompt_template = {
            "daily":   DAILY_ANALYSIS_PROMPT,
            "weekly":  WEEKLY_ANALYSIS_PROMPT,
            "monthly": MONTHLY_ANALYSIS_PROMPT,
        }.get(report_type, DAILY_ANALYSIS_PROMPT)

        prompt = prompt_template.format(
            date=date_str,
            week=period_label("weekly"),
            month=period_label("monthly"),
            raw_data=self._compress_raw_data(raw_data),
        )

        # ── Claude API 호출 ────────────────────
        try:
            result = await self._client.complete_json(
                prompt=prompt,
                system=SYSTEM_PROMPT,
                max_tokens=8192,
            )
        except Exception:
            logger.error(f"Claude API 실패\n{traceback.format_exc()}")
            return self._fallback_report(report_type, date_str)

        if not result:
            logger.error("Claude 응답이 비어있음 — 폴백 리포트 반환")
            return self._fallback_report(report_type, date_str)

        report = self._build_report(result, report_type, date_str, raw_data)
        logger.info(
            f"Claude 분석 완료 — sentiment={report.sentiment.value}, "
            f"confidence={report.confidence:.2f}"
        )
        return report

    async def analyze_daily(
        self,
        raw_data: dict[str, Any],
    ) -> AgentReport:
        return await self.analyze(raw_data, "daily")

    async def analyze_weekly(
        self,
        raw_data: dict[str, Any],
    ) -> AgentReport:
        return await self.analyze(raw_data, "weekly")

    async def analyze_monthly(
        self,
        raw_data: dict[str, Any],
    ) -> AgentReport:
        return await self.analyze(raw_data, "monthly")

    # ──────────────────────────────────────────
    # 데이터 압축 (Claude 입력 최적화)
    # ──────────────────────────────────────────

    def _compress_raw_data(self, raw_data: dict[str, Any]) -> str:
        """
        원시 데이터에서 Claude 에 전달할 핵심 수치만 추출·압축.

        FRED 각 시리즈 → 최신 2개 값(날짜+수치+변화)
        yfinance ETF  → 최신 종가, 전일 대비 수익률, 5일 수익률
        BOK ECOS      → 최신값 + 파생 지표
        이벤트/뉴스   → 향후 이벤트 상위 10건, 서프라이즈 상위 5건
        """
        summary: dict[str, Any] = {}

        # ── FRED 6개 그룹 ──────────────────────
        for group in ("interest_rates", "inflation", "gdp",
                      "employment", "consumer", "pmi_trade"):
            group_data = raw_data.get(group, {})
            group_out: dict[str, Any] = {}
            for key, obs_list in group_data.items():
                if obs_list and isinstance(obs_list, list):
                    latest   = obs_list[0]   # FRED desc 정렬 → index 0 이 최신
                    previous = obs_list[1] if len(obs_list) >= 2 else {}
                    group_out[key] = {
                        "latest":   {
                            "date":  latest.get("date"),
                            "value": latest.get("value"),
                        },
                        "previous": {
                            "date":  previous.get("date"),
                            "value": previous.get("value"),
                        },
                        "change": self._fred_change(latest, previous),
                    }
                else:
                    group_out[key] = None
            summary[group] = group_out

        # ── yfinance ETF/FX 요약 ──────────────
        yf_data   = raw_data.get("market_data", {})
        etf_summary = yf_data.get("summary", {})

        # 구버전 호환: market_etf 키도 처리
        if not etf_summary:
            for ticker, data in raw_data.get("market_etf", {}).items():
                if data and data.get("close"):
                    closes = data["close"]
                    dates  = data.get("dates", [])
                    etf_summary[ticker] = {
                        "latest_close": closes[-1] if closes else None,
                        "latest_date":  dates[-1]  if dates  else None,
                        "change_pct":   self._etf_change_pct(closes),
                        "5d_return":    self._etf_n_return(closes, 5),
                    }

        summary["market_etf"] = etf_summary

        # ── 한국 거시 (BOK ECOS) ──────────────
        korea_raw = raw_data.get("korea", {})
        korea_out: dict[str, Any] = {}
        for key, rows in korea_raw.items():
            if key.startswith("kr_spread") or key.endswith("_mom"):
                korea_out[key] = rows   # 이미 파생된 수치
            elif rows and isinstance(rows, list):
                latest = rows[-1]   # ECOS asc 정렬 → 마지막이 최신
                prev   = rows[-2] if len(rows) >= 2 else {}
                korea_out[key] = {
                    "latest":   {"date": latest.get("TIME"),  "value": latest.get("DATA_VALUE")},
                    "previous": {"date": prev.get("TIME"),    "value": prev.get("DATA_VALUE")},
                }
            else:
                korea_out[key] = None
        summary["korea"] = korea_out

        # ── 이벤트/뉴스 요약 ─────────────────
        events = raw_data.get("events", {})
        summary["upcoming_events"] = events.get("upcoming_events", [])[:10]
        summary["surprises"]       = events.get("surprises", [])[:5]
        summary["fed_statements"]  = [
            {"title": a.get("title", ""), "published": a.get("published", "")}
            for a in events.get("fed_statements", [])[:5]
        ]

        summary["fetch_date"]  = raw_data.get("meta", {}).get("fetch_date", today_str())
        summary["report_type"] = raw_data.get("meta", {}).get("report_type", "daily")

        return json.dumps(summary, ensure_ascii=False, indent=2)

    # ──────────────────────────────────────────
    # AgentReport 조립
    # ──────────────────────────────────────────

    def _build_report(
        self,
        result: dict[str, Any],
        report_type_str: str,
        date_str: str,
        raw_data: dict[str, Any],
    ) -> AgentReport:
        """Claude 응답 dict → AgentReport 변환."""

        key_signals = [
            KeySignal(
                name=s.get("name", ""),
                value=s.get("value", ""),
                unit=s.get("unit", ""),
                change=s.get("change", ""),
                significance=s.get("significance", "medium"),
                description=s.get("description", ""),
            )
            for s in result.get("key_signals", [])
        ]

        investment_ideas = [
            InvestmentIdea(
                ticker=i.get("ticker", ""),
                name=i.get("name", ""),
                direction=i.get("direction", "neutral"),
                rationale=i.get("rationale", ""),
                time_horizon=i.get("time_horizon", "1M"),
                target_price=i.get("target_price"),
                stop_loss=i.get("stop_loss"),
            )
            for i in result.get("investment_ideas", [])
        ]

        outlook_raw = result.get("market_outlook", {})
        market_outlook = MarketOutlook(
            base=outlook_raw.get("base", ""),
            bull=outlook_raw.get("bull", ""),
            bear=outlook_raw.get("bear", ""),
        )

        # raw_data_refs: 수집 성공한 소스 목록
        refs: list[str] = []
        for group in ("interest_rates", "inflation", "gdp",
                      "employment", "consumer", "pmi_trade"):
            refs += [
                f"FRED:{key}"
                for key, val in raw_data.get(group, {}).items()
                if val
            ]
        korea = raw_data.get("korea", {})
        refs += [f"BOK_ECOS:{k}" for k, v in korea.items() if v]

        market_data = raw_data.get("market_data", {})
        for group in ("bond_etf", "global_etf", "market_etf", "fx"):
            refs += [f"yfinance:{t}" for t in market_data.get(group, {})]

        return AgentReport(
            agent_id=AGENT_ID,
            report_type=ReportType(report_type_str),
            timestamp=now_iso(),
            period=period_label(report_type_str),
            summary=result.get("summary", [])[:3],
            sentiment=Sentiment(result.get("sentiment", "neutral")),
            confidence=float(result.get("confidence", 0.5)),
            key_signals=key_signals,
            market_outlook=market_outlook,
            investment_ideas=investment_ideas,
            risks=result.get("risks", []),
            telegram_summary=result.get("telegram_summary", ""),
            raw_data_refs=refs,
            raw_data={},
        )

    def _fallback_report(
        self,
        report_type_str: str,
        date_str: str,
    ) -> AgentReport:
        """Claude 실패 시 최소 정보 폴백 리포트."""
        return AgentReport(
            agent_id=AGENT_ID,
            report_type=ReportType(report_type_str),
            timestamp=now_iso(),
            period=period_label(report_type_str),
            summary=[
                "Claude API 분석 실패 — 데이터 수집은 완료됨",
                "수동 확인 필요",
            ],
            sentiment=Sentiment.NEUTRAL,
            confidence=0.0,
            telegram_summary="⚠️ [매크로] Claude 분석 실패. 수동 확인 바람.",
        )

    # ──────────────────────────────────────────
    # 계산 유틸
    # ──────────────────────────────────────────

    @staticmethod
    def _fred_change(latest: dict, previous: dict) -> str:
        """FRED 두 관측값 간 변화량 문자열."""
        try:
            v1 = float(latest.get("value", "nan"))
            v0 = float(previous.get("value", "nan"))
            diff = v1 - v0
            sign = "+" if diff >= 0 else ""
            return f"{sign}{diff:.3f}"
        except (ValueError, TypeError):
            return "N/A"

    @staticmethod
    def _etf_change_pct(closes: list[float]) -> str:
        try:
            if len(closes) < 2 or closes[-2] == 0:
                return "N/A"
            pct  = (closes[-1] - closes[-2]) / closes[-2] * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.2f}%"
        except Exception:
            return "N/A"

    @staticmethod
    def _etf_n_return(closes: list[float], n: int = 5) -> str:
        try:
            if len(closes) < 2:
                return "N/A"
            start = closes[-min(n, len(closes))]
            if start == 0:
                return "N/A"
            pct  = (closes[-1] - start) / start * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.2f}%"
        except Exception:
            return "N/A"
