"""
shared/telegram_client.py
텔레그램 메시지 발송 공통 클라이언트.

모든 에이전트는 이 모듈의 send_report() 하나만 호출한다.
"""

from __future__ import annotations

import asyncio
import traceback
from typing import Optional

import httpx
from dotenv import load_dotenv

from shared.schema import AgentReport, Sentiment
from shared.utils import get_env, get_logger, require_env, truncate

load_dotenv()

logger = get_logger("telegram_client")

# 텔레그램 API 베이스 URL
_TG_API = "https://api.telegram.org/bot{token}/{method}"

# 에이전트별 이모지 매핑
_AGENT_EMOJI: dict[str, str] = {
    "semiconductor": "🔬",
    "fx":            "💱",
    "macro":         "🌐",
    "commodities":   "🛢️",
    "biotech":       "🧬",
    "us_market":     "🇺🇸",
    "krx":           "🇰🇷",
    "quant":         "📊",
    "industrials":   "🏭",
    "financials":    "🏦",
    "consumer":      "🛍️",
    "geopolitics":   "🗺️",
    "orchestrator":  "🎯",
}

_SENTIMENT_EMOJI: dict[str, str] = {
    Sentiment.BULLISH.value:  "🟢",
    Sentiment.BEARISH.value:  "🔴",
    Sentiment.NEUTRAL.value:  "⚪",
    Sentiment.MIXED.value:    "🟡",
}


# ──────────────────────────────────────────────
# 메시지 포맷 빌더
# ──────────────────────────────────────────────

def _format_report_message(report: AgentReport) -> str:
    """AgentReport를 텔레그램 메시지 텍스트로 변환한다. (MarkdownV2)"""
    agent_emoji = _AGENT_EMOJI.get(report.agent_id, "📌")
    sent_emoji  = _SENTIMENT_EMOJI.get(report.sentiment.value, "⚪")

    # 에이전트 헤더
    lines: list[str] = [
        f"{agent_emoji} *{report.agent_id.upper()} 에이전트*",
        f"📅 {report.period} | {report.report_type.value.upper()} 리포트",
        f"심리: {sent_emoji} {report.sentiment.value.upper()}  "
        f"신뢰도: {report.confidence * 100:.0f}%",
        "",
    ]

    # telegram_summary 우선 사용, 없으면 summary 조합
    if report.telegram_summary:
        lines.append("📝 *요약*")
        lines.append(report.telegram_summary)
    elif report.summary:
        lines.append("📝 *요약*")
        for i, s in enumerate(report.summary[:3], 1):
            lines.append(f"{i}\\. {s}")

    # 핵심 시그널 (최대 3개)
    if report.key_signals:
        lines.append("")
        lines.append("📡 *핵심 시그널*")
        for sig in report.key_signals[:3]:
            change_str = f" {sig.change}" if sig.change else ""
            lines.append(f"• {sig.name}: {sig.value}{sig.unit}{change_str}")

    # 투자 아이디어 (최대 2개)
    if report.investment_ideas:
        lines.append("")
        lines.append("💡 *투자 아이디어*")
        for idea in report.investment_ideas[:2]:
            direction_emoji = "📈" if idea.direction == "long" else "📉" if idea.direction == "short" else "➡️"
            lines.append(
                f"{direction_emoji} {idea.ticker} ({idea.name}) — {idea.rationale}"
            )

    # 주요 리스크 (최대 2개)
    if report.risks:
        lines.append("")
        lines.append("⚠️ *주요 리스크*")
        for risk in report.risks[:2]:
            lines.append(f"• {risk}")

    return "\n".join(lines)


def _escape_md(text: str) -> str:
    """텔레그램 MarkdownV2 특수문자 이스케이프."""
    specials = r"_*[]()~`>#+-=|{}.!"
    for ch in specials:
        text = text.replace(ch, f"\\{ch}")
    return text


# ──────────────────────────────────────────────
# 저수준 발송 함수
# ──────────────────────────────────────────────

async def _send_message(
    token: str,
    chat_id: str,
    text: str,
    parse_mode: str = "Markdown",
    disable_preview: bool = True,
) -> bool:
    """텔레그램 sendMessage API 호출. 성공 True, 실패 False."""
    url = _TG_API.format(token=token, method="sendMessage")
    payload = {
        "chat_id":                  chat_id,
        "text":                     truncate(text, 4000),
        "parse_mode":               parse_mode,
        "disable_web_page_preview": disable_preview,
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            logger.debug(f"텔레그램 전송 성공 — chat_id={chat_id}")
            return True
    except httpx.HTTPStatusError as e:
        logger.error(f"텔레그램 HTTP 오류 {e.response.status_code}: {e.response.text}")
        return False
    except Exception:
        logger.error(f"텔레그램 전송 실패\n{traceback.format_exc()}")
        return False


# ──────────────────────────────────────────────
# 공개 인터페이스 (BaseAgent 에서 호출)
# ──────────────────────────────────────────────

async def send_report(
    report: AgentReport,
    token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> bool:
    """
    AgentReport를 텔레그램으로 전송한다.
    token, chat_id 가 None 이면 .env 에서 로드한다.

    Returns:
        bool: 전송 성공 여부
    """
    tg_token   = token   or get_env("TELEGRAM_BOT_TOKEN")
    tg_chat_id = chat_id or get_env("TELEGRAM_CHAT_ID")

    if not tg_token or not tg_chat_id:
        logger.warning(
            "TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 가 설정되지 않아 전송을 건너뜁니다."
        )
        return False

    text = _format_report_message(report)
    return await _send_message(tg_token, tg_chat_id, text)


async def send_text(
    message: str,
    token: Optional[str] = None,
    chat_id: Optional[str] = None,
    parse_mode: str = "Markdown",
) -> bool:
    """
    임의의 텍스트를 텔레그램으로 전송한다.
    Layer-2/3 에서 토론 결과, 최종 보고서 전송 등에 활용.
    """
    tg_token   = token   or get_env("TELEGRAM_BOT_TOKEN")
    tg_chat_id = chat_id or get_env("TELEGRAM_CHAT_ID")

    if not tg_token or not tg_chat_id:
        logger.warning(
            "TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 가 설정되지 않아 전송을 건너뜁니다."
        )
        return False

    return await _send_message(tg_token, tg_chat_id, message, parse_mode)


async def send_document(
    file_path: str,
    caption: str = "",
    token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> bool:
    """
    파일(HTML, PDF 등)을 텔레그램으로 첨부 전송한다.
    원본 fx_agent의 HTML 리포트 첨부 기능과 동일.
    """
    import httpx
    from pathlib import Path

    tg_token   = token   or get_env("TELEGRAM_BOT_TOKEN")
    tg_chat_id = chat_id or get_env("TELEGRAM_CHAT_ID")

    if not tg_token or not tg_chat_id:
        logger.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 미설정 — 파일 전송 건너뜀")
        return False

    fp = Path(file_path)
    if not fp.exists():
        logger.warning(f"파일 없음 — 전송 건너뜀: {file_path}")
        return False

    url = _TG_API.format(token=tg_token, method="sendDocument")
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            with open(fp, "rb") as f:
                resp = await client.post(
                    url,
                    data={"chat_id": tg_chat_id, "caption": caption[:1024]},
                    files={"document": (fp.name, f, "text/html")},
                )
            resp.raise_for_status()
            logger.info(f"텔레그램 파일 전송 성공 — {fp.name}")
            return True
    except httpx.HTTPStatusError as e:
        logger.error(f"텔레그램 파일 전송 HTTP 오류 {e.response.status_code}: {e.response.text}")
        return False
    except Exception:
        logger.error(f"텔레그램 파일 전송 실패\n{traceback.format_exc()}")
        return False


async def send_reports_batch(
    reports: list[AgentReport],
    delay_sec: float = 0.5,
) -> list[bool]:
    """
    여러 리포트를 순차적으로 전송한다 (텔레그램 rate limit 방지).
    delay_sec: 메시지 간 대기 시간 (초)
    """
    results: list[bool] = []
    for report in reports:
        ok = await send_report(report)
        results.append(ok)
        if delay_sec > 0:
            await asyncio.sleep(delay_sec)
    return results
