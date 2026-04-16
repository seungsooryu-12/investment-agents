"""
layer1_agents/industrials/analyzer/claude_engine.py

산업재 에이전트 전용 Claude API 분석 엔진

역할:
  - 일간/주간/월간 프롬프트 선택 및 호출
  - 시장 스냅샷 + 뉴스 다이제스트 + 수주지표 → Claude 입력 압축
  - 응답 JSON 파싱 → AgentReport 조립
  - 실패 시 폴백 리포트 생성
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

from layer1_agents.industrials.prompts import (
    SYSTEM_PROMPT,
    DAILY_ANALYSIS_PROMPT,
    WEEKLY_ANALYSIS_PROMPT,
    MONTHLY_ANALYSIS_PROMPT,
)
from layer1_agents.industrials.config.industrials_config import (
    THEMES,
    get_ticker_meta,
)

logger = get_logger("industrials.analyzer.claude_engine")

AGENT_ID = "industrials"


class IndustrialsClaudeEngine:
    """산업재 분석용 Claude API 엔진"""

    def __init__(self, client: Optional[ClaudeClient] = None) -> None:
        self._client      = client or ClaudeClient()
        self._ticker_meta = get_ticker_meta()

    # ──────────────────────────────────────────
    # 퍼블릭: 리포트 타입별 분석
    # ──────────────────────────────────────────

    async def analyze(
        self,
        raw_data: dict[str, Any],
        report_type: str = "daily",
    ) -> AgentReport:
        """
        raw_data → Claude 분석 → AgentReport

        Args:
            raw_data:    fetcher.fetch_all() 결과
            report_type: daily | weekly | monthly
        """
        date_str = raw_data.get("meta", {}).get("fetch_date", today_str())
        logger.info(f"Claude 분석 시작 — type={report_type}, date={date_str}")

        # ── 입력 데이터 압축 ───────────────────
        market_snapshot = self._build_market_snapshot(raw_data)
        news_digest     = raw_data.get("news", {}).get("digest", "뉴스 데이터 없음")
        order_summary   = raw_data.get("orders", {}).get("summary_text", "수주 데이터 없음")

        # ── 프롬프트 선택 및 포맷팅 ────────────
        template = {
            "daily":   DAILY_ANALYSIS_PROMPT,
            "weekly":  WEEKLY_ANALYSIS_PROMPT,
            "monthly": MONTHLY_ANALYSIS_PROMPT,
        }.get(report_type, DAILY_ANALYSIS_PROMPT)

        prompt = template.format(
            date=date_str,
            week=period_label("weekly"),
            month=period_label("monthly"),
            market_snapshot=market_snapshot,
            news_digest=news_digest[:4000],      # 토큰 제한
            order_summary=order_summary[:2000],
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
            logger.error("Claude 응답 비어있음 — 폴백 반환")
            return self._fallback_report(report_type, date_str)

        report = self._build_report(result, report_type, date_str, raw_data)
        logger.info(
            f"Claude 분석 완료 — sentiment={report.sentiment.value}, "
            f"confidence={report.confidence:.2f}, "
            f"ideas={len(report.investment_ideas)}"
        )
        return report

    # ──────────────────────────────────────────
    # 시장 스냅샷 압축
    # ──────────────────────────────────────────

    def _build_market_snapshot(self, raw_data: dict[str, Any]) -> str:
        """yfinance 데이터 → Claude 입력용 텍스트 압축"""
        market = raw_data.get("market", {})
        lines: list[str] = ["=== 산업재 시장 스냅샷 ===\n"]

        # ── 테마별 요약 ─────────────────────────
        themes_data = market.get("themes", {})
        for theme_id, theme_val in themes_data.items():
            if not isinstance(theme_val, dict):
                continue
            label   = THEMES.get(theme_id, {}).get("label", theme_id)
            summary = theme_val.get("summary", {})
            if not summary:
                continue

            avg_chg  = summary.get("avg_chg_1d_pct", 0)
            g_count  = summary.get("gainers_count", 0)
            l_count  = summary.get("losers_count", 0)
            total    = summary.get("ticker_count", 0)
            lines.append(
                f"[{label}] 평균 {avg_chg:+.1f}% | "
                f"상승 {g_count} / 하락 {l_count} / 전체 {total}"
            )

            # 상위 등락 종목
            for g in summary.get("top_gainers", [])[:2]:
                lines.append(f"  ▲ {g['name']}({g['ticker']}) {g['chg']:+.1f}%")
            for l in summary.get("top_losers", [])[:2]:
                lines.append(f"  ▼ {l['name']}({l['ticker']}) {l['chg']:+.1f}%")
            lines.append("")

        # ── 벤치마크 ────────────────────────────
        benchmarks = market.get("benchmarks", {})
        if benchmarks:
            lines.append("[섹터 벤치마크]")
            for ticker, data in benchmarks.items():
                if isinstance(data, dict):
                    name = data.get("name", ticker)
                    chg  = data.get("chg_1d_pct", 0)
                    close= data.get("latest_close", "N/A")
                    lines.append(f"  {name}: {close} ({chg:+.2f}%)")
            lines.append("")

        # ── 매크로 지표 (구리, 원유 → 원가 영향) ─
        macro = market.get("macro_indicators", {})
        macro_targets = {
            "HG=F": "구리(원가지표)",
            "CL=F": "WTI원유",
            "^TNX": "미국10년금리",
            "^KS11": "KOSPI",
            "^GSPC": "S&P500",
        }
        if macro:
            lines.append("[매크로 지표]")
            for ticker, label in macro_targets.items():
                data = macro.get(ticker)
                if data and isinstance(data, dict):
                    chg   = data.get("chg_1d_pct", 0)
                    close = data.get("latest_close", "N/A")
                    lines.append(f"  {label}: {close} ({chg:+.2f}%)")
            lines.append("")

        # ── 전체 Top Movers ─────────────────────
        movers = market.get("top_movers", {})
        if movers.get("gainers"):
            lines.append("[오늘의 급등 산업재 종목]")
            for g in movers["gainers"][:5]:
                lines.append(
                    f"  ▲ {g['name']}({g['ticker']}) [{g['theme']}] {g['chg_1d_pct']:+.1f}%"
                )
        if movers.get("losers"):
            lines.append("[오늘의 급락 산업재 종목]")
            for l in movers["losers"][:5]:
                lines.append(
                    f"  ▼ {l['name']}({l['ticker']}) [{l['theme']}] {l['chg_1d_pct']:+.1f}%"
                )

        return "\n".join(lines)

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
        """Claude 응답 dict → AgentReport"""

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

        # raw_data_refs 구성
        refs: list[str] = []
        market = raw_data.get("market", {})
        for theme_id, theme_val in market.get("themes", {}).items():
            for ticker in theme_val.get("tickers", {}).keys():
                refs.append(f"yfinance:{ticker}")
        for ticker in market.get("benchmarks", {}).keys():
            refs.append(f"yfinance:{ticker}")

        news_counts = raw_data.get("news", {}).get("counts", {})
        if news_counts.get("total"):
            refs.append(f"news:total={news_counts['total']}")

        # 확장 필드 (raw_data에 저장)
        extra = {
            "theme_analysis":   result.get("theme_analysis", {}),
            "trending_themes":  result.get("trending_themes", []),
            "structural_trends": result.get("structural_trends", []),
            "order_cycle":      result.get("order_cycle_analysis", {}),
            "sector_rotation":  result.get("sector_rotation", {}),
            "portfolio_strategy": result.get("portfolio_strategy", {}),
            "korea_outlook":    result.get("korea_industrials_outlook", {}),
        }

        # sentiment 파싱 (안전)
        sentiment_str = result.get("sentiment", "neutral")
        try:
            sentiment = Sentiment(sentiment_str)
        except ValueError:
            sentiment = Sentiment.NEUTRAL

        return AgentReport(
            agent_id=AGENT_ID,
            report_type=ReportType(report_type_str),
            timestamp=now_iso(),
            period=period_label(report_type_str),
            summary=result.get("summary", [])[:3],
            sentiment=sentiment,
            confidence=float(result.get("confidence", 0.5)),
            key_signals=key_signals,
            market_outlook=market_outlook,
            investment_ideas=investment_ideas,
            risks=result.get("risks", []),
            telegram_summary=result.get("telegram_summary", ""),
            raw_data_refs=refs,
            raw_data=extra,
        )

    def _fallback_report(
        self, report_type_str: str, date_str: str
    ) -> AgentReport:
        """Claude 실패 시 최소 폴백 리포트"""
        return AgentReport(
            agent_id=AGENT_ID,
            report_type=ReportType(report_type_str),
            timestamp=now_iso(),
            period=period_label(report_type_str),
            summary=[
                "Claude API 분석 실패 — 데이터 수집은 완료됨",
                "방산·조선·기계·우주·철강·원전 데이터 수집 완료",
                "수동 확인 필요",
            ],
            sentiment=Sentiment.NEUTRAL,
            confidence=0.0,
            telegram_summary="⚠️ [산업재] Claude 분석 실패. 수동 확인 바람.",
        )
