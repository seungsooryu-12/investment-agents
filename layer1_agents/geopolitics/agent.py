"""
layer1_agents/geopolitics/agent.py
지정학 에이전트 — BaseAgent 상속
미중관계, 대만, 중동, 한반도, 러시아·우크라이나 지정학 리스크 분석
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
from shared.utils import today_str, now_iso, period_label

from layer1_agents.geopolitics.fetcher import fetch_all
from layer1_agents.geopolitics.analyzer.claude_engine import GeopoliticsClaudeEngine
from layer1_agents.geopolitics.reporter.report_builder import build_report, save_report

logger = logging.getLogger("agent.geopolitics")

AGENT_ID = "geopolitics"


class GeopoliticsAgent(BaseAgent):
    """
    지정학 리스크 분석 에이전트.

    수집 소스:
      - GDELT 2.0 Doc API: 지정학 이벤트 (미중, 대만, 중동, 한반도, 러우)
      - RSS 뉴스: Reuters, BBC, AP, Al Jazeera, Nikkei Asia 등
      - yfinance: 금, 원유, 방산 ETF, 아시아 ETF, VIX

    출력: AgentReport (sentiment, 지역별 리스크, 한국 영향, 투자 아이디어)
    """

    AGENT_ID = AGENT_ID

    def __init__(self):
        super().__init__()
        self._report_type: str = "daily"
        self._claude = GeopoliticsClaudeEngine(ClaudeClient())
        self._analysis: dict = {}   # analyze() 결과 캐시 (reporter에서 재활용)

    # ──────────────────────────────────────────────
    # BaseAgent 추상 메서드 구현
    # ──────────────────────────────────────────────

    async def fetch_data(self) -> dict[str, Any]:
        logger.info(f"지정학 데이터 수집 시작: report_type={self._report_type}")
        return await fetch_all(self._report_type)

    async def analyze(self, raw_data: dict[str, Any]) -> AgentReport:
        logger.info(f"지정학 분석 시작: report_type={self._report_type}")

        news_digest     = raw_data.get("news_digest",     "")
        market_snapshot = raw_data.get("market_snapshot", "")
        gdelt_summary   = raw_data.get("gdelt_summary",   "")

        # Claude 분석 (보고서 유형에 따라 분기)
        if self._report_type == "daily":
            analysis = await self._claude.analyze_daily(
                news_digest, market_snapshot, gdelt_summary
            )
        elif self._report_type == "weekly":
            analysis = await self._claude.analyze_weekly(
                news_digest, market_snapshot, gdelt_summary
            )
        else:  # monthly
            analysis = await self._claude.analyze_monthly(
                news_digest, market_snapshot, gdelt_summary
            )

        self._analysis = analysis  # 캐시

        # AgentReport 조립
        report = build_report(analysis, raw_data, self._report_type)
        logger.info(
            f"지정학 리포트 생성 완료: "
            f"sentiment={report.sentiment}, "
            f"confidence={report.confidence:.2f}, "
            f"risk_level={analysis.get('overall_risk_level',5)}"
        )
        return report

    # ──────────────────────────────────────────────
    # run() 오버라이드 — 상태 주입 + 출력 강화
    # ──────────────────────────────────────────────

    async def run(
        self, report_type: str = "daily", send_telegram: bool = True
    ) -> AgentReport:
        self._report_type = report_type
        self._analysis    = {}

        try:
            print("[1/4] 📡 지정학 데이터 수집 중 (GDELT + RSS + yfinance)...")
            raw_data = await self.fetch_data()

            news_count  = raw_data.get("news", {}).get("geo_filtered", 0)
            asset_count = len(raw_data.get("assets", {}).get("assets", {}))
            sig_count   = len(raw_data.get("assets", {}).get("risk_signals", []))
            print(
                f"[2/4] 🧠 Claude AI 분석 중... "
                f"(뉴스 {news_count}건, 자산 {asset_count}종목, "
                f"리스크 시그널 {sig_count}건, 30~60초 소요)"
            )
            report = await self.analyze(raw_data)

            print("[3/4] 💾 리포트 저장 중...")
            save_report(report, raw_data, self._analysis)

            print(
                f"[4/4] 📨 텔레그램 전송 중..."
                if send_telegram else "[4/4] 텔레그램 전송 스킵"
            )
            if send_telegram:
                await self._send_telegram(report)

            # 결과 요약 출력
            risk_level = self._analysis.get("overall_risk_level", "?")
            risk_trend = self._analysis.get("risk_trend", "")
            print(f"\n✅ 지정학 에이전트 완료!")
            print(f"   심리: {report.sentiment.value.upper()}  신뢰도: {report.confidence*100:.0f}%")
            print(f"   종합 지정학 리스크: {risk_level}/10 ({risk_trend})")
            if report.summary:
                print(f"   요약: {report.summary[0]}")

            # 지역별 리스크 요약
            for reg in self._analysis.get("regional_risks", [])[:3]:
                rl = reg.get("risk_level", 5)
                region = reg.get("region", "")
                print(f"   [{region}] 리스크 {rl}/10")

            return report

        except Exception as e:
            logger.error(f"지정학 에이전트 실행 실패: {e}")
            import traceback; traceback.print_exc()
            return self._fallback_report()

    async def _send_telegram(self, report: AgentReport) -> None:
        """텍스트 리포트 + HTML 파일 첨부"""
        try:
            await tg_send_report(report)
        except Exception as e:
            logger.warning(f"텔레그램 텍스트 전송 실패: {e}")

        # HTML 첨부 파일 전송
        try:
            html_path = Path("outputs") / "daily" / today_str() / "geopolitics_report.html"
            if html_path.exists():
                caption = f"🌐 지정학 리포트 {today_str()} — 상세 HTML"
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
            summary=[
                "지정학 에이전트 오류 발생",
                "데이터 수집 실패",
                "재시도 필요",
            ],
            sentiment=Sentiment.NEUTRAL,
            confidence=0.1,
            telegram_summary="⚠️ 지정학 에이전트 오류 — 관리자 확인 필요",
        )


# ── CLI 진입점 ──────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    from dotenv import load_dotenv

    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    load_dotenv()

    parser = argparse.ArgumentParser(description="Geopolitics Agent")
    parser.add_argument(
        "--type",  default="daily",
        choices=["daily", "weekly", "monthly"],
        help="리포트 유형",
    )
    parser.add_argument("--no-tg", action="store_true", help="텔레그램 전송 안 함")
    args = parser.parse_args()

    agent = GeopoliticsAgent()
    asyncio.run(agent.run(report_type=args.type, send_telegram=not args.no_tg))
