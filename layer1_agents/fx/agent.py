"""
layer1_agents/fx/agent.py
FX 에이전트 — BaseAgent 상속, 환율 일간/주간/월간 분석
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
from shared.schema import AgentReport
from shared.claude_client import ClaudeClient
from shared.telegram_client import (
    send_report as tg_send_report,
    send_text as tg_send_text,
    send_document as tg_send_document,
)
from shared.utils import today_str, require_env

from layer1_agents.fx.fetcher import fetch_all
from layer1_agents.fx.analyzer.claude_engine import FXClaudeEngine
from layer1_agents.fx.reporter.report_builder import (
    build_daily_report, save_daily_report,
)

logger = logging.getLogger("agent.fx")

AGENT_ID = "fx"


class FXAgent(BaseAgent):
    """환율 분석 에이전트"""

    AGENT_ID = AGENT_ID   # BaseAgent.__init__ 이 self.AGENT_ID 를 읽으므로 반드시 대문자

    def __init__(self):
        super().__init__()
        self._report_type: str = "daily"
        self._claude = FXClaudeEngine(ClaudeClient())

    # ──────────────────────────────────────────────
    # BaseAgent 추상 메서드 구현
    # ──────────────────────────────────────────────

    async def fetch_data(self) -> dict[str, Any]:
        logger.info(f"FX 데이터 수집 시작: report_type={self._report_type}")
        return await fetch_all(self._report_type)

    async def analyze(self, raw_data: dict[str, Any]) -> AgentReport:
        logger.info(f"FX 분석 시작: report_type={self._report_type}")

        yf_data = raw_data.get("yfinance", {})
        analysis_text  = yf_data.get("analysis_text", "")
        validation_text = raw_data.get("validation", {}).get("report_text", "")

        # Claude 분석
        if self._report_type == "daily":
            analysis = await self._claude.analyze_daily(analysis_text, validation_text)
        else:
            analysis = await self._claude.analyze_weekly(analysis_text)

        # AgentReport 조립
        report = build_daily_report(analysis, raw_data)
        logger.info(f"FX 리포트 생성 완료: sentiment={report.sentiment}, confidence={report.confidence:.2f}")
        return report

    # ──────────────────────────────────────────────
    # run() 오버라이드 — report_type 주입
    # ──────────────────────────────────────────────

    async def run(self, report_type: str = "daily", send_telegram: bool = True) -> AgentReport:
        self._report_type = report_type

        try:
            print("[1/4] 📡 환율 데이터 수집 중...")
            raw_data = await self.fetch_data()

            currencies = raw_data.get("yfinance", {}).get("snapshot", {}).get("currencies", [])
            print(f"[2/4] 🧠 Claude AI 분석 중... (통화쌍 {len(currencies)}개, 30~60초 소요)")
            report   = await self.analyze(raw_data)

            print("[3/4] 💾 리포트 저장 중...")
            chart_paths = [Path(p) for p in raw_data.get("chart_paths", [])]
            save_daily_report(report, raw_data, chart_paths)

            print(f"[4/4] 📨 텔레그램 전송 중..." if send_telegram else "[4/4] 텔레그램 전송 스킵")
            if send_telegram:
                await self._send_telegram(report, raw_data)

            print(f"\n✅ FX 에이전트 완료!")
            print(f"   심리: {report.sentiment.value.upper()}  신뢰도: {report.confidence*100:.0f}%")
            print(f"   요약: {report.summary[0] if report.summary else ''}")
            return report

        except Exception as e:
            logger.error(f"FX 에이전트 실행 실패: {e}")
            import traceback; traceback.print_exc()
            return self._fallback_report()

    async def _send_telegram(self, report: AgentReport, raw_data: dict):
        """텍스트 리포트 + HTML 파일 첨부 — 기존 fx_agent 방식과 동일."""
        try:
            # 1) 텍스트 메시지
            await tg_send_report(report)
        except Exception as e:
            logger.warning(f"텔레그램 텍스트 전송 실패: {e}")

        # 2) HTML 파일 첨부 (저장 경로 추론)
        try:
            from shared.utils import today_str
            from pathlib import Path
            html_path = Path("outputs") / "daily" / today_str() / "fx_report.html"
            if html_path.exists():
                caption = f"💱 환율 리포트 {today_str()} — 상세 HTML"
                await tg_send_document(str(html_path), caption=caption)
            else:
                logger.warning(f"HTML 파일 없음 — 첨부 생략: {html_path}")
        except Exception as e:
            logger.warning(f"텔레그램 HTML 첨부 전송 실패: {e}")

    def _fallback_report(self) -> AgentReport:
        from shared.schema import Sentiment, ReportType
        from shared.utils import today_str, now_iso
        return AgentReport(
            agent_id=AGENT_ID,
            report_type=ReportType.DAILY,
            timestamp=now_iso(),
            period=today_str(),
            summary=["FX 에이전트 오류 발생", "데이터 수집 실패", "재시도 필요"],
            sentiment=Sentiment.NEUTRAL,
            confidence=0.1,
            telegram_summary="⚠️ FX 에이전트 오류 — 관리자 확인 필요",
        )


# ── CLI 진입점 ──────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    from dotenv import load_dotenv
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    load_dotenv()

    parser = argparse.ArgumentParser(description="FX Agent")
    parser.add_argument("--type",  default="daily", choices=["daily", "weekly", "monthly"])
    parser.add_argument("--no-tg", action="store_true", help="텔레그램 전송 안 함")
    args = parser.parse_args()

    agent = FXAgent()
    asyncio.run(agent.run(report_type=args.type, send_telegram=not args.no_tg))
