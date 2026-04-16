"""
layer1_agents/macro/reporter/telegram_formatter.py

텔레그램 메시지 포매터.

역할:
    - AgentReport → 텔레그램 발송용 마크다운 메시지 조립
    - 일간/주간/월간 포맷 분기
    - 수익률 곡선 + 경기침체 스코어 요약 블록 포함
    - 300자 요약(telegram_summary) 외에 풀 메시지도 지원
"""

from __future__ import annotations

from typing import Any

from shared.schema import AgentReport, Sentiment
from shared.utils import get_logger, today_str, period_label

logger = get_logger("macro.reporter.telegram")

# 감성 이모지 매핑
SENTIMENT_EMOJI: dict[str, str] = {
    "bullish":  "📈",
    "bearish":  "📉",
    "neutral":  "➡️",
    "mixed":    "↔️",
}

# 신호 중요도 이모지
SIGNIFICANCE_EMOJI: dict[str, str] = {
    "high":   "🔴",
    "medium": "🟡",
    "low":    "⚪",
}


class MacroTelegramFormatter:
    """텔레그램 메시지 포매터 클래스"""

    MAX_FULL_MSG_LEN = 4000    # 텔레그램 메시지 최대 길이

    # ──────────────────────────────────────────
    # 메인 포매팅
    # ──────────────────────────────────────────

    def format(
        self,
        report: AgentReport,
        yield_curve_dict: dict[str, Any] | None = None,
        recession_risk: dict[str, Any] | None = None,
        report_type: str = "daily",
    ) -> str:
        """
        리포트 타입에 따라 텔레그램 메시지 문자열 반환.

        Args:
            report:           AgentReport
            yield_curve_dict: YieldCurveAnalyzer.to_dict() 결과 (선택)
            recession_risk:   IndicatorParser.recession_score() 결과 (선택)
            report_type:      daily | weekly | monthly

        Returns:
            텔레그램 마크다운 문자열
        """
        if report_type == "daily":
            return self._format_daily(report, yield_curve_dict, recession_risk)
        elif report_type == "weekly":
            return self._format_weekly(report, yield_curve_dict, recession_risk)
        else:
            return self._format_monthly(report)

    # ──────────────────────────────────────────
    # 일간 포맷
    # ──────────────────────────────────────────

    def _format_daily(
        self,
        report: AgentReport,
        yield_dict: dict[str, Any] | None,
        recession: dict[str, Any] | None,
    ) -> str:
        sentiment_emoji = SENTIMENT_EMOJI.get(report.sentiment.value, "➡️")
        confidence_bar  = self._confidence_bar(report.confidence)

        lines: list[str] = [
            f"🏦 *매크로 일간 리포트* — {today_str()}",
            f"",
            f"{sentiment_emoji} *심리:* {report.sentiment.value.upper()}  "
            f"{confidence_bar} {report.confidence*100:.0f}%",
            f"",
        ]

        # 요약 3줄
        if report.summary:
            lines.append("📋 *핵심 요약*")
            for s in report.summary[:3]:
                lines.append(f"• {s}")
            lines.append("")

        # 수익률 곡선 블록
        if yield_dict:
            yc_block = self._yield_curve_block(yield_dict)
            if yc_block:
                lines.extend(yc_block)
                lines.append("")

        # 경기침체 스코어
        if recession and recession.get("score", 0) >= 20:
            rec_block = self._recession_block(recession)
            lines.extend(rec_block)
            lines.append("")

        # 핵심 시그널 (high 우선, 최대 4개)
        high_signals = [
            s for s in report.key_signals
            if getattr(s, "significance", "medium") == "high"
        ][:4]
        if high_signals:
            lines.append("🔴 *핵심 시그널*")
            for sig in high_signals:
                val   = f"{sig.value}{sig.unit}" if sig.unit else sig.value
                chg   = f" ({sig.change})" if sig.change else ""
                lines.append(f"• *{sig.name}* {val}{chg}")
                if sig.description:
                    lines.append(f"  └ {sig.description}")
            lines.append("")

        # 투자 아이디어 (최대 3개)
        if report.investment_ideas:
            lines.append("💡 *투자 아이디어*")
            for idea in report.investment_ideas[:3]:
                direction_emoji = "🔼" if idea.direction == "long" else "🔽" if idea.direction == "short" else "↔️"
                lines.append(
                    f"• {direction_emoji} *{idea.ticker}* ({idea.name}) "
                    f"— {idea.time_horizon}"
                )
                if idea.rationale:
                    lines.append(f"  └ {idea.rationale[:80]}")
            lines.append("")

        # 아웃룩
        if report.market_outlook and report.market_outlook.base:
            lines.append("🔭 *기본 시나리오*")
            lines.append(report.market_outlook.base[:200])
            lines.append("")

        # 리스크 (최대 2개)
        if report.risks:
            lines.append("⚠️ *주요 리스크*")
            for r in report.risks[:2]:
                lines.append(f"• {r[:100]}")

        msg = "\n".join(lines)
        return self._truncate(msg)

    # ──────────────────────────────────────────
    # 주간 포맷
    # ──────────────────────────────────────────

    def _format_weekly(
        self,
        report: AgentReport,
        yield_dict: dict[str, Any] | None,
        recession: dict[str, Any] | None,
    ) -> str:
        sentiment_emoji = SENTIMENT_EMOJI.get(report.sentiment.value, "➡️")
        period = period_label("weekly")

        lines: list[str] = [
            f"🏦 *매크로 주간 리포트* — {period}",
            f"",
            f"{sentiment_emoji} *심리:* {report.sentiment.value.upper()}  "
            f"신뢰도 {report.confidence*100:.0f}%",
            f"",
        ]

        # 요약
        if report.summary:
            lines.append("📋 *주간 핵심 요약*")
            for s in report.summary:
                lines.append(f"• {s}")
            lines.append("")

        # 수익률 곡선 블록
        if yield_dict:
            yc_block = self._yield_curve_block(yield_dict)
            if yc_block:
                lines.extend(yc_block)
                lines.append("")

        # 경기침체 스코어
        if recession and recession.get("score", 0) >= 20:
            lines.extend(self._recession_block(recession))
            lines.append("")

        # 시그널 상위 6개
        top_signals = sorted(
            report.key_signals,
            key=lambda s: {"high": 0, "medium": 1, "low": 2}.get(
                getattr(s, "significance", "medium"), 1
            ),
        )[:6]
        if top_signals:
            lines.append("📊 *주요 시그널*")
            for sig in top_signals:
                emoji = SIGNIFICANCE_EMOJI.get(getattr(sig, "significance", "medium"), "⚪")
                val   = f"{sig.value}{sig.unit}" if sig.unit else sig.value
                chg   = f" ({sig.change})" if sig.change else ""
                lines.append(f"{emoji} *{sig.name}* {val}{chg}")
            lines.append("")

        # 투자 아이디어 (최대 5개)
        if report.investment_ideas:
            lines.append("💡 *투자 아이디어*")
            for idea in report.investment_ideas[:5]:
                dir_emoji = "🔼" if idea.direction == "long" else "🔽" if idea.direction == "short" else "↔️"
                lines.append(
                    f"• {dir_emoji} *{idea.ticker}* — {idea.rationale[:80] if idea.rationale else ''}"
                )
            lines.append("")

        # Bull/Bear 시나리오
        if report.market_outlook:
            if report.market_outlook.bull:
                lines.append(f"🟢 *Bull:* {report.market_outlook.bull[:150]}")
            if report.market_outlook.bear:
                lines.append(f"🔴 *Bear:* {report.market_outlook.bear[:150]}")
            lines.append("")

        # 리스크 (최대 3개)
        if report.risks:
            lines.append("⚠️ *리스크 요인*")
            for r in report.risks[:3]:
                lines.append(f"• {r[:120]}")

        msg = "\n".join(lines)
        return self._truncate(msg)

    # ──────────────────────────────────────────
    # 월간 포맷 (간략 버전)
    # ──────────────────────────────────────────

    def _format_monthly(self, report: AgentReport) -> str:
        sentiment_emoji = SENTIMENT_EMOJI.get(report.sentiment.value, "➡️")
        period = period_label("monthly")

        lines: list[str] = [
            f"🏦 *매크로 월간 리포트* — {period}",
            f"",
            f"{sentiment_emoji} *심리:* {report.sentiment.value.upper()}  "
            f"신뢰도 {report.confidence*100:.0f}%",
            f"",
        ]

        if report.summary:
            lines.append("📋 *월간 핵심 요약*")
            for s in report.summary:
                lines.append(f"• {s}")
            lines.append("")

        if report.market_outlook and report.market_outlook.base:
            lines.append("🔭 *기본 시나리오*")
            lines.append(report.market_outlook.base[:300])
            lines.append("")

        if report.investment_ideas:
            lines.append("💡 *전략적 투자 아이디어*")
            for idea in report.investment_ideas[:6]:
                dir_emoji = "🔼" if idea.direction == "long" else "🔽" if idea.direction == "short" else "↔️"
                lines.append(
                    f"• {dir_emoji} *{idea.ticker}* ({idea.name}) [{idea.time_horizon}]"
                )
            lines.append("")

        if report.risks:
            lines.append("⚠️ *주요 리스크*")
            for r in report.risks[:4]:
                lines.append(f"• {r[:120]}")

        msg = "\n".join(lines)
        return self._truncate(msg)

    # ──────────────────────────────────────────
    # 수익률 곡선 블록
    # ──────────────────────────────────────────

    def _yield_curve_block(self, yield_dict: dict[str, Any]) -> list[str]:
        """수익률 곡선 요약 블록 라인 리스트."""
        lines: list[str] = ["📐 *수익률 곡선*"]

        us_shape = yield_dict.get("us_curve_shape", "")
        shape_emoji = "🔴" if us_shape == "inverted" else "🟡" if us_shape == "flat" else "🟢"
        lines.append(f"{shape_emoji} 미국 곡선: *{us_shape.upper()}*")

        spreads = yield_dict.get("us_spreads_bp", {})
        sp_10y2y = spreads.get("10y_2y")
        sp_10y3m = spreads.get("10y_3m")
        if sp_10y2y is not None:
            lines.append(f"• 10Y-2Y: *{sp_10y2y:+.0f}bp*")
        if sp_10y3m is not None:
            lines.append(f"• 10Y-3M: *{sp_10y3m:+.0f}bp*")

        kr = yield_dict.get("korea", {})
        kr_sp = kr.get("spread_10y3y_bp")
        if kr_sp is not None:
            lines.append(f"• 한국 10Y-3Y: *{kr_sp:+.0f}bp*")

        real = yield_dict.get("real_rates", {})
        rr = real.get("real_10y")
        bei = real.get("breakeven_10y")
        if rr is not None:
            lines.append(f"• 실질금리: *{rr:.2f}%*")
        if bei is not None:
            lines.append(f"• BEI 10Y: *{bei:.2f}%*")

        insights = yield_dict.get("insights", [])
        if insights:
            lines.append(f"└ {insights[0][:100]}")

        return lines

    # ──────────────────────────────────────────
    # 경기침체 스코어 블록
    # ──────────────────────────────────────────

    def _recession_block(self, recession: dict[str, Any]) -> list[str]:
        """경기침체 스코어 요약 블록 라인 리스트."""
        score = recession.get("score", 0)
        level = recession.get("level", "low")
        triggered = recession.get("triggered_signals", [])

        level_emoji = {
            "low":       "🟢",
            "moderate":  "🟡",
            "high":      "🔴",
            "very_high": "🚨",
        }.get(level, "⚪")

        lines = [
            f"{level_emoji} *경기침체 리스크:* {level.upper()} ({score}/100)",
        ]
        if triggered:
            lines.append("• 트리거: " + " / ".join(triggered[:3]))
        return lines

    # ──────────────────────────────────────────
    # 유틸
    # ──────────────────────────────────────────

    @staticmethod
    def _confidence_bar(confidence: float) -> str:
        """신뢰도 → 간단 진행 바 (5칸)."""
        filled = round(confidence * 5)
        return "█" * filled + "░" * (5 - filled)

    def _truncate(self, msg: str) -> str:
        """텔레그램 최대 길이 초과 시 자르기."""
        if len(msg) <= self.MAX_FULL_MSG_LEN:
            return msg
        return msg[: self.MAX_FULL_MSG_LEN - 20] + "\n\n... (생략됨)"
