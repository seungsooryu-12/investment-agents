"""
layer1_agents/us_market/agent.py
미국 주식시장 에이전트 — BaseAgent 상속.

커버리지: S&P500 / NASDAQ / 섹터 로테이션 / VIX / Mag7 / FRED 크레딧 지표
데이터소스: yfinance + FRED API
실행주기:   일간(평일 07:00), 주간(일요일 00:00), 월간(월말)
"""

from __future__ import annotations

# ── 직접 실행 시 프로젝트 루트를 PYTHONPATH에 추가 ──────────────
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
# ────────────────────────────────────────────────────────────────

import asyncio
import logging
from typing import Any

from shared.base_agent import BaseAgent
from shared.schema import AgentReport, Sentiment, ReportType
from shared.claude_client import ClaudeClient
from shared.telegram_client import (
    send_report as tg_send_report,
    send_document as tg_send_document,
)
from shared.utils import today_str, now_iso

from layer1_agents.us_market.fetcher import fetch_all
from layer1_agents.us_market.analyzer.claude_engine import USMarketClaudeEngine
from layer1_agents.us_market.reporter.report_builder import build_report, save_report

logger = logging.getLogger("agent.us_market")

AGENT_ID = "us_market"


class USMarketAgent(BaseAgent):
    """미국 주식시장 분석 에이전트 (S&P500 / NASDAQ / 섹터 로테이션)"""

    AGENT_ID = AGENT_ID

    def __init__(self) -> None:
        super().__init__()
        self._report_type: str = "daily"
        self._claude = USMarketClaudeEngine(ClaudeClient())

    # ──────────────────────────────────────────────
    # BaseAgent 추상 메서드 구현
    # ──────────────────────────────────────────────

    async def fetch_data(self) -> dict[str, Any]:
        logger.info(f"미국 주식시장 데이터 수집 시작: report_type={self._report_type}")
        return await fetch_all(self._report_type)

    async def analyze(self, raw_data: dict[str, Any]) -> AgentReport:
        logger.info(f"미국 주식시장 분석 시작: report_type={self._report_type}")
        analysis_text = raw_data.get("analysis_text", "")

        if self._report_type == "daily":
            analysis = await self._claude.analyze_daily(analysis_text)
        elif self._report_type == "weekly":
            analysis = await self._claude.analyze_weekly(analysis_text)
        else:
            analysis = await self._claude.analyze_monthly(analysis_text)

        report = build_report(analysis, raw_data, self._report_type)
        logger.info(
            f"US Market 리포트 생성 완료: sentiment={report.sentiment}, "
            f"confidence={report.confidence:.2f}, "
            f"phase={analysis.get('market_phase', '?')}"
        )
        return report

    # ──────────────────────────────────────────────
    # run() 오버라이드 — report_type 주입 + 저장/텔레그램
    # ──────────────────────────────────────────────

    async def run(
        self,
        report_type: str = "daily",
        send_telegram: bool = True,
    ) -> AgentReport:
        self._report_type = report_type

        try:
            print("[1/4] 📡 미국 주식시장 데이터 수집 중... (yfinance + FRED)")
            raw_data = await self.fetch_data()

            vix = raw_data.get("vix_level", 0)
            regime = raw_data.get("vix_regime", "?").upper()
            breadth = raw_data.get("market_breadth_score", 0)
            print(
                f"[2/4] 🧠 Claude AI 분석 중... "
                f"(VIX {vix:.1f} [{regime}], 폭점수 {breadth:+.2f}, 30~60초 소요)"
            )
            report = await self.analyze(raw_data)

            print("[3/4] 💾 리포트 저장 중...")
            save_report(report, raw_data, report_type)

            print(f"[4/4] 📨 텔레그램 전송 중..." if send_telegram else "[4/4] 텔레그램 전송 스킵")
            if send_telegram:
                await self._send_telegram(report)

            print(f"\n✅ US Market 에이전트 완료!")
            print(f"   심리: {report.sentiment.value.upper()}  신뢰도: {report.confidence*100:.0f}%")
            if report.summary:
                for line in report.summary:
                    print(f"   • {line}")

            if report.telegram_summary:
                print("\n" + "─" * 55)
                print("📱 텔레그램 요약:")
                print("─" * 55)
                print(report.telegram_summary)
                print("─" * 55)

            return report

        except Exception as e:
            logger.error(f"US Market 에이전트 실행 실패: {e}")
            import traceback; traceback.print_exc()
            return self._fallback_report()

    async def _send_telegram(self, report: AgentReport) -> None:
        """텍스트 리포트 전송 + HTML 파일 첨부"""
        try:
            await tg_send_report(report)
        except Exception as e:
            logger.warning(f"텔레그램 텍스트 전송 실패: {e}")

        try:
            html_path = Path("outputs") / self._report_type / today_str() / "us_market_report.html"
            if html_path.exists():
                caption = f"🇺🇸 미국 주식시장 리포트 {today_str()} — 상세 HTML"
                await tg_send_document(str(html_path), caption=caption)
            else:
                logger.warning(f"HTML 파일 없음 — 첨부 생략: {html_path}")
        except Exception as e:
            logger.warning(f"텔레그램 HTML 첨부 전송 실패: {e}")

    def _fallback_report(self) -> AgentReport:
        return AgentReport(
            agent_id=AGENT_ID,
            report_type=ReportType.DAILY,
            timestamp=now_iso(),
            period=today_str(),
            summary=["US Market 에이전트 오류 발생", "데이터 수집 실패", "재시도 필요"],
            sentiment=Sentiment.NEUTRAL,
            confidence=0.1,
            telegram_summary="⚠️ 미국 시장 에이전트 오류 — 관리자 확인 필요",
        )


# ── CLI 진입점 ──────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    from dotenv import load_dotenv
    load_dotenv()

    parser = argparse.ArgumentParser(description="US Market Agent")
    parser.add_argument(
        "--type", default="daily",
        choices=["daily", "weekly", "monthly"],
        help="리포트 종류",
    )
    parser.add_argument("--no-tg", action="store_true", help="텔레그램 전송 안 함")
    args = parser.parse_args()

    agent = USMarketAgent()
    asyncio.run(agent.run(report_type=args.type, send_telegram=not args.no_tg))
