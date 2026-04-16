"""
layer1_agents/macro/reporter/weekly_report.py

주간 거시경제 리포트 조립기.

일간 리포트 대비 추가 항목:
    - 이번 주 주요 지표 서프라이즈 요약
    - 주간 ETF 성과 요약 (채권 / 글로벌 / 시장)
    - 다음 주 주목 이벤트 목록
    - 수익률 곡선 주간 변화 코멘트
"""

from __future__ import annotations

from typing import Any

from shared.schema import AgentReport, KeySignal
from shared.utils import get_logger, period_label

from layer1_agents.macro.analyzer.yield_curve import YieldCurveSnapshot, CurveShape
from layer1_agents.macro.reporter.daily_report import MacroDailyReporter

logger = get_logger("macro.reporter.weekly")


class MacroWeeklyReporter(MacroDailyReporter):
    """주간 매크로 리포트 조립 클래스 (DailyReporter 상속·확장)"""

    def build_weekly(
        self,
        report: AgentReport,
        yield_snap: YieldCurveSnapshot,
        recession_risk: dict[str, Any],
        raw_data: dict[str, Any],
    ) -> AgentReport:
        """
        주간 리포트 조립.
        DailyReporter.build() 이후 추가 보강.
        """
        # ── 기본 보강 (수익률 곡선·경기침체 신호) ──
        report = self.build(report, yield_snap, recession_risk, raw_data)

        # ── 주간 전용: ETF 성과 요약 시그널 ──────
        etf_signals = self._weekly_etf_signals(raw_data)
        report.key_signals = list(report.key_signals) + etf_signals

        # ── 주간 전용: 서프라이즈 요약 → summary 보강 ──
        surprise_note = self._surprise_summary(raw_data)
        if surprise_note and len(report.summary) < 3:
            report.summary.append(surprise_note)

        # ── 주간 전용: 다음 주 이벤트 → risks 에 추가 ──
        next_events = self._next_week_events(raw_data)
        if next_events:
            report.risks = list(report.risks) + [next_events]

        logger.info(
            f"주간 리포트 조립 완료 — "
            f"signals={len(report.key_signals)}, "
            f"period={period_label('weekly')}"
        )
        return report

    # ──────────────────────────────────────────
    # 주간 ETF 성과 시그널
    # ──────────────────────────────────────────

    def _weekly_etf_signals(
        self,
        raw_data: dict[str, Any],
    ) -> list[KeySignal]:
        """주간 채권/시장 ETF 성과 → KeySignal 리스트."""
        signals: list[KeySignal] = []
        market_data = raw_data.get("market_data", {})
        summary = market_data.get("summary", {})

        # 주요 ETF 선별
        highlight_tickers = {
            "TLT":      "20년+ 미국 국채 ETF",
            "HYG":      "하이일드 회사채 ETF",
            "SPY":      "S&P 500 ETF",
            "EEM":      "이머징마켓 ETF",
            "DX-Y.NYB": "달러 인덱스(DXY)",
        }

        for ticker, name in highlight_tickers.items():
            info = summary.get(ticker)
            if not info:
                continue
            ret_5d = info.get("5d_return", "N/A")
            latest = info.get("latest_close")
            if latest is None:
                continue

            signals.append(KeySignal(
                name=f"{name} ({ticker})",
                value=f"{latest:.2f}",
                unit="USD",
                change=ret_5d,
                significance="medium",
                description=f"주간 수익률 {ret_5d} / {info.get('52w_high_pos', 'N/A')}",
            ))

        return signals

    # ──────────────────────────────────────────
    # 서프라이즈 요약
    # ──────────────────────────────────────────

    def _surprise_summary(self, raw_data: dict[str, Any]) -> str:
        """이번 주 경제 지표 서프라이즈 요약 문장."""
        events = raw_data.get("events", {})
        surprises = events.get("surprises", [])
        if not surprises:
            return ""

        pos = [s for s in surprises if (s.get("actual", 0) or 0) > (s.get("estimate", 0) or 0)]
        neg = [s for s in surprises if (s.get("actual", 0) or 0) < (s.get("estimate", 0) or 0)]

        parts = []
        if pos:
            names = ", ".join(s.get("event", "")[:20] for s in pos[:2])
            parts.append(f"예상 상회: {names}")
        if neg:
            names = ", ".join(s.get("event", "")[:20] for s in neg[:2])
            parts.append(f"예상 하회: {names}")

        return "이번 주 서프라이즈 — " + " / ".join(parts) if parts else ""

    # ──────────────────────────────────────────
    # 다음 주 이벤트
    # ──────────────────────────────────────────

    def _next_week_events(self, raw_data: dict[str, Any]) -> str:
        """다음 주 주목 경제 이벤트 목록 문자열."""
        events = raw_data.get("events", {})
        upcoming = events.get("upcoming_events", [])
        if not upcoming:
            return ""

        lines = []
        for ev in upcoming[:5]:
            date  = ev.get("date", "")
            event = ev.get("event", "")[:40]
            est   = ev.get("estimate", "")
            if date and event:
                line = f"{date} {event}"
                if est:
                    line += f" (예상: {est})"
                lines.append(line)

        return "📅 다음 주 주요 이벤트: " + " | ".join(lines) if lines else ""
