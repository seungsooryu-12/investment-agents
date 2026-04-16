"""
텔레그램 마크다운 메시지 포맷터
AgentReport 또는 분석 JSON을 텔레그램 MarkdownV2 메시지로 변환
"""

import logging
from typing import Any, Optional

from shared.schema import AgentReport, Sentiment

logger = logging.getLogger("agent.commodities.telegram_formatter")

# 센티먼트 이모지
SENTIMENT_EMOJI = {
    Sentiment.BULLISH: "🟢",
    Sentiment.BEARISH: "🔴",
    Sentiment.NEUTRAL: "⚪",
    Sentiment.MIXED:   "🟡",
}

# 변동률 이모지
def _chg_emoji(chg: Optional[float]) -> str:
    if chg is None:
        return "➖"
    return "🟢" if chg > 0 else "🔴" if chg < 0 else "➖"


def format_daily_telegram(
    analysis: dict[str, Any],
    prices: Optional[dict[str, Any]] = None,
    date_str: str = "",
) -> str:
    """일간 분석 → 텔레그램 메시지 (15줄 이내)"""

    lines = []

    # 헤더
    lines.append(f"🛢️ *원자재 데일리* ({date_str})")
    lines.append("")

    # 가격 스냅샷 (prices dict에서)
    if prices:
        lines.extend(_format_price_section(prices))
        lines.append("")

    # 핵심 한줄
    snapshot = analysis.get("snapshot", {})
    if snapshot:
        energy_summary = snapshot.get("energy", "")
        if energy_summary:
            lines.append(f"💡 *핵심*: {_escape_md(energy_summary[:80])}")
            lines.append("")

    # 모니터링 포인트
    monitoring = analysis.get("monitoring_points", [])
    if monitoring:
        lines.append("📌 *모니터링*")
        for i, point in enumerate(monitoring[:3], 1):
            lines.append(f"{i}\\. {_escape_md(str(point)[:60])}")

    # 15줄 제한
    msg = "\n".join(lines[:18])

    # 4000자 제한
    if len(msg) > 3900:
        msg = msg[:3900] + "\n\\.\\.\\."

    return msg


def format_weekly_telegram(
    analysis: dict[str, Any],
    period: str = "",
) -> str:
    """주간 분석 → 텔레그램 메시지"""

    lines = []
    lines.append(f"🛢️ *원자재 위클리* ({_escape_md(period)})")
    lines.append("")

    # 요약
    summary = analysis.get("summary", [])
    if isinstance(summary, list):
        for s in summary[:3]:
            lines.append(f"• {_escape_md(str(s)[:80])}")
    elif isinstance(summary, str):
        lines.append(f"• {_escape_md(summary[:200])}")
    lines.append("")

    # 투자 아이디어
    ideas = analysis.get("investment_ideas", [])
    if ideas:
        lines.append("💡 *투자 아이디어*")
        for idea in ideas[:3]:
            if isinstance(idea, dict):
                text = f"{idea.get('ticker', '')} {idea.get('direction', '')} — {idea.get('rationale', '')}"
            else:
                text = str(idea)
            lines.append(f"• {_escape_md(text[:80])}")

    msg = "\n".join(lines[:20])
    if len(msg) > 3900:
        msg = msg[:3900] + "\n\\.\\.\\."

    return msg


def _format_price_section(prices: dict[str, Any]) -> list[str]:
    """가격 섹션 포맷"""
    lines = []

    # 에너지
    energy_items = _extract_prices(prices, ["CL=F", "BZ=F", "NG=F"])
    if energy_items:
        lines.append("*에너지*")
        lines.append(" \\| ".join(energy_items))

    # 금속
    metal_items = _extract_prices(prices, ["GC=F", "HG=F"])
    if metal_items:
        lines.append("*금속*")
        lines.append(" \\| ".join(metal_items))

    # 농산물
    agri_items = _extract_prices(prices, ["ZC=F", "ZW=F", "ZS=F"])
    if agri_items:
        lines.append("*농산물*")
        lines.append(" \\| ".join(agri_items))

    return lines


def _extract_prices(prices: dict[str, Any], tickers: list[str]) -> list[str]:
    """가격 dict에서 특정 티커 가격 추출 + 포맷"""
    items = []

    TICKER_NAMES = {
        "CL=F": "WTI", "BZ=F": "브렌트", "NG=F": "천가스",
        "GC=F": "금", "SI=F": "은", "HG=F": "구리", "PL=F": "백금",
        "ZC=F": "옥수수", "ZW=F": "밀", "ZS=F": "대두",
    }

    for ticker in tickers:
        data = prices.get(ticker)
        if not isinstance(data, dict):
            continue

        closes = data.get("close", [])
        if not closes:
            continue

        latest = closes[-1]
        prev = closes[-2] if len(closes) >= 2 else latest
        chg_pct = ((latest - prev) / prev * 100) if prev != 0 else 0

        name = TICKER_NAMES.get(ticker, ticker)
        emoji = _chg_emoji(chg_pct)

        items.append(f"{name} ${latest:.1f} {emoji}{chg_pct:+.1f}%")

    return [_escape_md(item) for item in items]


def _escape_md(text: str) -> str:
    """MarkdownV2 특수문자 이스케이프"""
    special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']

    # 이미 이스케이프된 문자는 건너뛰기
    result = []
    i = 0
    while i < len(text):
        if i + 1 < len(text) and text[i] == '\\':
            result.append(text[i])
            result.append(text[i + 1])
            i += 2
        elif text[i] in special_chars:
            result.append('\\')
            result.append(text[i])
            i += 1
        else:
            result.append(text[i])
            i += 1

    return "".join(result)
