"""
layer1_agents/macro/agent.py

거시경제 분석 에이전트.

BaseAgent 를 상속하고 fetch_data() + analyze() 만 구현한다.

수집: FRED(금리·인플레·GDP·고용·PMI) + BOK ECOS + yfinance ETF/FX + 경제 이벤트
분석: Claude API + 수익률 곡선 분석 + 경기침체 복합 스코어
보고: 일간/주간/월간 리포트 → 텔레그램 전송
"""

from __future__ import annotations

# ── 직접 실행 시 프로젝트 루트를 PYTHONPATH에 추가 ──────────────
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
# ────────────────────────────────────────────────────────────────

import asyncio
import traceback

from dotenv import load_dotenv

from shared.base_agent import BaseAgent
from shared.claude_client import ClaudeClient
from shared.schema import AgentReport, ReportType, Sentiment
from shared.utils import get_logger, now_iso, period_label, save_report_json, today_str

from layer1_agents.macro.fetcher import fetch_all
from layer1_agents.macro.analyzer.claude_engine import MacroClaudeEngine
from layer1_agents.macro.analyzer.yield_curve import YieldCurveAnalyzer
from layer1_agents.macro.analyzer.indicator_parser import IndicatorParser
from layer1_agents.macro.reporter.daily_report import MacroDailyReporter
from layer1_agents.macro.reporter.weekly_report import MacroWeeklyReporter
from layer1_agents.macro.reporter.telegram_formatter import MacroTelegramFormatter

load_dotenv()

logger = get_logger("agent.macro")


class MacroAgent(BaseAgent):
    """
    글로벌 거시경제 분석 에이전트.

    수집: FRED 금리·인플레·GDP·고용·PMI + BOK ECOS + yfinance ETF/FX + 경제 이벤트
    분석: Claude API + 수익률 곡선 전문 분석 + 경기침체 복합 스코어
    보고: 일간/주간/월간 AgentReport → JSON 저장 → 텔레그램 전송
    """

    AGENT_ID = "macro"

    def __init__(self) -> None:
        super().__init__()
        self._claude       = ClaudeClient()
        self._engine       = MacroClaudeEngine(client=self._claude)
        self._yield_curve  = YieldCurveAnalyzer()
        self._indicator    = IndicatorParser()
        self._daily_rpt    = MacroDailyReporter()
        self._weekly_rpt   = MacroWeeklyReporter()
        self._tg_fmt       = MacroTelegramFormatter()
        self._report_type: str = "daily"
        logger.info("MacroAgent 초기화 완료")

    # ──────────────────────────────────────────
    # BaseAgent 추상 메서드 구현
    # ──────────────────────────────────────────

    async def fetch_data(self) -> dict:
        """거시경제 데이터 수집 — fetcher.fetch_all() 위임."""
        return await fetch_all(report_type=self._report_type)

    async def analyze(self, raw_data: dict) -> AgentReport:
        """수집된 raw_data 를 분석하여 AgentReport 반환."""
        report_type_str = raw_data.get("meta", {}).get("report_type", "daily")

        # ── 1. Claude 분석 ──────────────────────
        report = await self._engine.analyze(raw_data, report_type_str)

        # ── 2. 수익률 곡선 분석 ─────────────────
        yield_snap = self._yield_curve.analyze(raw_data)
        yield_dict = self._yield_curve.to_dict(yield_snap)

        # ── 3. 경기침체 스코어 ───────────────────
        recession_risk = self._indicator.recession_score(raw_data, yield_dict)

        # ── 4. 리포트 보강 ──────────────────────
        if report_type_str == "weekly":
            report = self._weekly_rpt.build_weekly(
                report, yield_snap, recession_risk, raw_data
            )
        else:
            report = self._daily_rpt.build(
                report, yield_snap, recession_risk, raw_data
            )

        # ── 5. 텔레그램 메시지 보강 ─────────────
        if not report.telegram_summary:
            report.telegram_summary = self._tg_fmt.format(
                report,
                yield_curve_dict=yield_dict,
                recession_risk=recession_risk,
                report_type=report_type_str,
            )

        return report

    # ──────────────────────────────────────────
    # run() 오버라이드 — report_type 을 fetch 에 전달
    # ──────────────────────────────────────────

    async def run(
        self,
        report_type: str = "daily",
        send_telegram: bool = True,
    ) -> AgentReport | None:
        """
        수집 → 분석 → 저장 → 텔레그램 전송 파이프라인 실행.
        """
        self._report_type = report_type
        logger.info(f"[macro] run() 시작 — report_type={report_type}")

        # ── Step 1: 데이터 수집 ─────────────────
        try:
            print(f"[1/4] 📡 거시경제 데이터 수집 중...")
            raw_data = await fetch_all(report_type=report_type)
            raw_data.setdefault("meta", {})["report_type"] = report_type
        except Exception:
            logger.error(f"[macro] fetch_all() 실패\n{traceback.format_exc()}")
            return None

        # ── Step 2: 분석 ────────────────────────
        try:
            print(f"[2/4] 🧠 Claude AI 분석 + 수익률 곡선 분석 중... (30~60초 소요)")
            report = await self.analyze(raw_data)
            report.agent_id    = self.AGENT_ID
            report.report_type = ReportType(report_type)
            report.period      = report.period or period_label(report_type)
            report.timestamp   = now_iso()
        except Exception:
            logger.error(f"[macro] analyze() 실패\n{traceback.format_exc()}")
            return None

        # ── Step 3: 저장 ────────────────────────
        try:
            print(f"[3/4] 💾 리포트 저장 중...")
            path = save_report_json(self.AGENT_ID, report_type, report.to_dict())
            logger.info(f"[macro] 리포트 저장 → {path}")
        except Exception:
            logger.error(f"[macro] 저장 실패\n{traceback.format_exc()}")

        # ── Step 4: 텔레그램 ────────────────────
        print(f"[4/4] 📨 텔레그램 전송 중..." if send_telegram else "[4/4] 텔레그램 전송 스킵")
        if send_telegram:
            await self._send_telegram(report)

        # ── 완료 출력 ───────────────────────────
        print(f"\n✅ 매크로 에이전트 완료!")
        print(f"   심리: {report.sentiment.value.upper()}  신뢰도: {report.confidence*100:.0f}%")
        if report.summary:
            print(f"   요약: {report.summary[0]}")

        # 수익률 곡선 요약 출력
        try:
            yield_snap = self._yield_curve.analyze(raw_data)
            if yield_snap.spread_10y2y_bp is not None:
                shape = yield_snap.us_curve_shape.value.upper()
                print(f"   수익률 곡선: {shape} (10Y-2Y: {yield_snap.spread_10y2y_bp:+.0f}bp)")
            recession_risk = self._indicator.recession_score(
                raw_data, self._yield_curve.to_dict(yield_snap)
            )
            print(
                f"   경기침체 리스크: {recession_risk['level'].upper()} "
                f"(스코어: {recession_risk['score']}/100)"
            )
        except Exception:
            pass

        self._last_report = report
        return report


# ──────────────────────────────────────────────
# CLI 직접 실행 지원
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="거시경제 에이전트 실행")
    parser.add_argument(
        "--type", default="daily",
        choices=["daily", "weekly", "monthly"],
        help="리포트 종류",
    )
    parser.add_argument(
        "--no-tg", action="store_true",
        help="텔레그램 전송 건너뜀",
    )
    args = parser.parse_args()

    agent  = MacroAgent()
    report = asyncio.run(agent.run(report_type=args.type, send_telegram=not args.no_tg))

    if report:
        print("\n✅ 리포트 생성 완료")
        print(report.to_json(indent=2))
    else:
        print("❌ 리포트 생성 실패")
