"""
주간 리포트 생성
최근 5일 일간 데이터 종합 → 주간 변동률·추세 계산 → Claude 주간 분석
"""

import json
import logging
from typing import Any, Optional

from shared.schema import (
    AgentReport,
    KeySignal,
    InvestmentIdea,
    MarketOutlook,
    ReportType,
    Sentiment,
)
from shared.utils import (
    save_report_json,
    now_iso,
    week_label,
    get_output_path,
    period_label,
    list_reports,
)

logger = logging.getLogger("agent.commodities.weekly_report")

# sentiment 매핑
SENTIMENT_MAP = {
    "bullish":          Sentiment.BULLISH,
    "neutral_bullish":  Sentiment.BULLISH,
    "neutral":          Sentiment.NEUTRAL,
    "neutral_bearish":  Sentiment.BEARISH,
    "bearish":          Sentiment.BEARISH,
    "mixed":            Sentiment.MIXED,
}


def build_weekly_report(
    analysis: dict[str, Any],
    raw_data: dict[str, Any],
) -> AgentReport:
    """주간 분석 결과로 AgentReport 생성"""

    period = week_label()
    timestamp = now_iso()

    # summary
    summary = analysis.get("summary", [])
    if isinstance(summary, str):
        summary = [summary]
    if not summary:
        summary = ["원자재 시장 주간 종합 분석"]
    summary = summary[:3]

    # sentiment
    raw_sentiment = analysis.get("sentiment", "neutral")
    sentiment = SENTIMENT_MAP.get(raw_sentiment, Sentiment.NEUTRAL)

    # confidence
    confidence = analysis.get("confidence", 0.5)
    try:
        confidence = float(confidence)
    except (ValueError, TypeError):
        confidence = 0.5

    # key_signals
    key_signals = []
    for sig in analysis.get("key_signals", []):
        if isinstance(sig, dict):
            key_signals.append(KeySignal(
                name=sig.get("name", ""),
                value=str(sig.get("value", "")),
                unit=sig.get("unit", ""),
                change=str(sig.get("change", "")),
                significance=sig.get("significance", "medium"),
                description=sig.get("description", ""),
            ))
        elif isinstance(sig, str):
            key_signals.append(KeySignal(
                name=sig, value="", unit="", change="",
                significance="medium", description=sig,
            ))

    # market_outlook
    outlook = analysis.get("market_outlook", {})
    market_outlook = MarketOutlook(
        base=outlook.get("base", ""),
        bull=outlook.get("bull", ""),
        bear=outlook.get("bear", ""),
    )

    # investment_ideas (주간은 3~5개)
    investment_ideas = []
    for idea in analysis.get("investment_ideas", []):
        if isinstance(idea, dict):
            investment_ideas.append(InvestmentIdea(
                ticker=idea.get("ticker", ""),
                name=idea.get("name", ""),
                direction=idea.get("direction", "neutral"),
                rationale=idea.get("rationale", ""),
                time_horizon=idea.get("time_horizon", "1M"),
                target_price=idea.get("target_price"),
                stop_loss=idea.get("stop_loss"),
            ))
        elif isinstance(idea, str):
            investment_ideas.append(InvestmentIdea(
                ticker="", name="", direction="neutral",
                rationale=idea, time_horizon="1M",
            ))

    # risks
    risks = analysis.get("risks", [])

    # telegram_summary
    telegram_summary = analysis.get("telegram_summary", "")
    if not telegram_summary:
        telegram_summary = "; ".join(summary)[:300]

    report = AgentReport(
        agent_id="commodities",
        report_type=ReportType.WEEKLY,
        timestamp=timestamp,
        period=period,
        summary=summary,
        sentiment=sentiment,
        confidence=confidence,
        key_signals=key_signals,
        market_outlook=market_outlook,
        investment_ideas=investment_ideas,
        risks=risks,
        telegram_summary=telegram_summary,
        raw_data_refs=[f"outputs/commodities/weekly/{period}"],
        raw_data={"weekly_analysis": analysis},
    )

    return report


def load_daily_reports_for_week() -> list[dict[str, Any]]:
    """이번 주 일간 리포트 로드"""

    daily_paths = list_reports("daily", period_label("daily"))

    reports = []
    for path in daily_paths:
        if "commodities" in str(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    reports.append(json.load(f))
            except Exception as e:
                logger.warning(f"일간 리포트 로드 실패: {path}, {e}")

    logger.info(f"주간 분석용 일간 리포트 {len(reports)}건 로드")
    return reports


def save_weekly_report(report: AgentReport) -> Optional[str]:
    """주간 리포트 저장"""

    try:
        path = save_report_json(
            agent_id="commodities",
            report_type="weekly",
            data=report.to_dict(),
        )
        logger.info(f"주간 리포트 저장: {path}")
        return str(path)
    except Exception as e:
        logger.error(f"주간 리포트 저장 실패: {e}")
        return None
