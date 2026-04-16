"""
CommoditiesAgent — BaseAgent 상속
원자재 시장 분석 에이전트 메인 클래스

파이프라인:
  fetch_data() → 6개 collector 병렬 수집
  analyze()    → 기술적 분석 + 상관관계 + Claude AI 분석
  run()        → 수집 → 분석 → 저장 → 텔레그램 전송
"""
# ── 직접 실행 시 프로젝트 루트를 PYTHONPATH에 추가 ──────────────
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
# ────────────────────────────────────────────────────────────────

import asyncio
import json
import logging
import argparse
from typing import Any, Optional

from shared.base_agent import BaseAgent
from shared.schema import AgentReport, ReportType
from shared.claude_client import ClaudeClient
from shared.utils import get_logger, today_str, now_iso

from .fetcher import fetch_all
from .analyzer.technical import TechnicalAnalyzer, summarize_technical
from .analyzer.correlation import CorrelationAnalyzer, summarize_correlations
from .analyzer.claude_engine import CommoditiesClaudeEngine, build_market_data_summary
from .reporter.daily_report import build_daily_report, save_daily_report
from .reporter.weekly_report import build_weekly_report, save_weekly_report
from .reporter.telegram_formatter import format_daily_telegram, format_weekly_telegram
from .config.thresholds import check_price_spike, EVENT_TRIGGERS
from .prompts import (
    SYSTEM_PROMPT,
    DAILY_ANALYSIS_PROMPT,
    EVENT_DEEP_DIVE_PROMPT,
    TELEGRAM_SUMMARY_PROMPT,
    WEEKLY_ANALYSIS_PROMPT,
    MONTHLY_ANALYSIS_PROMPT,
)

logger = get_logger("agent.commodities")


class CommoditiesAgent(BaseAgent):
    """원자재 시장 분석 에이전트"""

    AGENT_ID = "commodities"

    def __init__(self):
        super().__init__(agent_id=self.AGENT_ID)
        self.claude_client = ClaudeClient()
        self.claude_engine = CommoditiesClaudeEngine(self.claude_client)
        self.technical_analyzer = TechnicalAnalyzer()
        self.correlation_analyzer = CorrelationAnalyzer()
        self._report_type = "daily"

    async def fetch_data(self) -> dict:
        """데이터 수집 (6개 collector 병렬)"""
        logger.info(f"데이터 수집 시작: report_type={self._report_type}")
        raw_data = await fetch_all(self._report_type)
        return raw_data

    async def analyze(self, raw_data: dict) -> AgentReport:
        """분석 파이프라인: 기술적 → 상관관계 → Claude → 리포트 생성"""

        report_type = self._report_type
        logger.info(f"분석 시작: report_type={report_type}")

        # Step 1. 기술적 분석
        try:
            technical_data = await self.technical_analyzer.analyze_all()
            technical_text = summarize_technical(technical_data)
            logger.info("기술적 분석 완료")
        except Exception as e:
            logger.error(f"기술적 분석 실패: {e}")
            technical_data = {}
            technical_text = "기술적 분석 데이터 없음"

        # Step 2. 상관관계 분석
        try:
            correlation_data = await self.correlation_analyzer.analyze_all()
            correlation_text = summarize_correlations(correlation_data)
            logger.info("상관관계 분석 완료")
        except Exception as e:
            logger.error(f"상관관계 분석 실패: {e}")
            correlation_data = {}
            correlation_text = ""

        # 시장 데이터 텍스트 요약
        market_data_text = build_market_data_summary(raw_data)
        if correlation_text:
            market_data_text += f"\n\n## 상관관계 분석\n{correlation_text}"

        # Step 3. Claude AI 분석
        if report_type == "daily":
            analysis = await self._analyze_daily(market_data_text, technical_text, raw_data)
        elif report_type == "weekly":
            analysis = await self._analyze_weekly(market_data_text, technical_text)
        elif report_type == "monthly":
            analysis = await self._analyze_monthly(market_data_text, technical_text)
        else:
            analysis = await self._analyze_daily(market_data_text, technical_text, raw_data)

        if analysis is None:
            logger.warning("Claude 분석 실패, fallback 리포트 생성")
            return self._fallback_report(report_type)

        # Step 4. 리포트 생성
        if report_type == "daily":
            report = build_daily_report(analysis, raw_data)
        elif report_type == "weekly":
            report = build_weekly_report(analysis, raw_data)
        else:
            report = build_daily_report(analysis, raw_data)  # monthly도 daily 형식 사용

        logger.info(f"리포트 생성 완료: sentiment={report.sentiment}, confidence={report.confidence}")
        return report

    async def _analyze_daily(
        self,
        market_data_text: str,
        technical_text: str,
        raw_data: dict,
    ) -> Optional[dict[str, Any]]:
        """일간 분석: 프롬프트#1 + 이벤트 트리거 시 프롬프트#2"""

        # 프롬프트 #1: 일간 시황
        analysis = await self.claude_engine.analyze_daily(
            market_data=market_data_text,
            technical_data=technical_text,
            prompt_template=DAILY_ANALYSIS_PROMPT,
            system_prompt=SYSTEM_PROMPT,
        )

        if analysis is None:
            return None

        # 이벤트 트리거 체크 → 프롬프트 #2 추가 호출
        event_analysis = await self._check_and_run_event_analysis(raw_data, analysis)
        if event_analysis:
            analysis["_event_deep_dive"] = event_analysis

        return analysis

    async def _analyze_weekly(
        self,
        market_data_text: str,
        technical_text: str,
    ) -> Optional[dict[str, Any]]:
        """주간 종합 분석"""

        return await self.claude_engine.analyze_weekly(
            market_data=market_data_text,
            technical_data=technical_text,
            prompt_template=WEEKLY_ANALYSIS_PROMPT,
            system_prompt=SYSTEM_PROMPT,
        )

    async def _analyze_monthly(
        self,
        market_data_text: str,
        technical_text: str,
    ) -> Optional[dict[str, Any]]:
        """월간 전략 분석"""

        return await self.claude_engine.analyze_monthly(
            market_data=market_data_text,
            technical_data=technical_text,
            prompt_template=MONTHLY_ANALYSIS_PROMPT,
            system_prompt=SYSTEM_PROMPT,
        )

    async def _check_and_run_event_analysis(
        self,
        raw_data: dict,
        daily_analysis: dict,
    ) -> Optional[dict[str, Any]]:
        """이벤트 트리거 체크 + 심층 분석"""

        # EIA 재고 발표 체크
        eia = raw_data.get("eia", {})
        crude_change = eia.get("crude_change")
        if crude_change and isinstance(crude_change, list) and len(crude_change) > 0:
            latest_change = crude_change[0].get("value")
            if latest_change is not None and EVENT_TRIGGERS.get("eia_inventory"):
                logger.info("EIA 원유재고 이벤트 트리거 발동")
                return await self.claude_engine.analyze_event(
                    event_type="EIA 주간 원유재고",
                    event_data=json.dumps(crude_change[:4], ensure_ascii=False),
                    consensus="시장 컨센서스 데이터 미확보",
                    prompt_template=EVENT_DEEP_DIVE_PROMPT,
                    system_prompt=SYSTEM_PROMPT,
                )

        # WASDE 발표일 체크
        usda = raw_data.get("usda", {})
        if usda.get("is_release_day") and EVENT_TRIGGERS.get("wasde_report"):
            logger.info("WASDE 발표일 이벤트 트리거 발동")
            return await self.claude_engine.analyze_event(
                event_type="USDA WASDE 월간 보고서",
                event_data=json.dumps(usda.get("data", {}), ensure_ascii=False, default=str)[:3000],
                consensus="전월 WASDE 대비 변동",
                prompt_template=EVENT_DEEP_DIVE_PROMPT,
                system_prompt=SYSTEM_PROMPT,
            )

        # 뉴스 키워드 트리거 체크
        news = raw_data.get("news", {})
        keyword_triggers = news.get("keyword_triggers", {})
        if keyword_triggers:
            trigger_name = list(keyword_triggers.keys())[0]
            trigger_news = keyword_triggers[trigger_name]
            logger.info(f"뉴스 키워드 트리거: {trigger_name}")
            return await self.claude_engine.analyze_event(
                event_type=f"뉴스 트리거: {trigger_name}",
                event_data=json.dumps(trigger_news[:3], ensure_ascii=False),
                consensus="해당 없음",
                prompt_template=EVENT_DEEP_DIVE_PROMPT,
                system_prompt=SYSTEM_PROMPT,
            )

        return None

    def _fallback_report(self, report_type: str) -> AgentReport:
        """Claude 분석 실패 시 최소 리포트"""

        from shared.schema import Sentiment, ReportType as RT, MarketOutlook

        rt_map = {"daily": RT.DAILY, "weekly": RT.WEEKLY, "monthly": RT.MONTHLY}

        return AgentReport(
            agent_id=self.AGENT_ID,
            report_type=rt_map.get(report_type, RT.DAILY),
            timestamp=now_iso(),
            period=today_str(),
            summary=["원자재 시장 분석 — Claude 응답 실패로 기본 리포트 생성"],
            sentiment=Sentiment.NEUTRAL,
            confidence=0.1,
            key_signals=[],
            market_outlook=MarketOutlook(base="", bull="", bear=""),
            investment_ideas=[],
            risks=["Claude API 응답 실패"],
            telegram_summary="⚠️ 원자재 에이전트: Claude 분석 실패, 데이터 수집만 완료",
            raw_data_refs=[],
        )

    async def run(self, report_type: str = "daily", send_telegram: bool = True) -> Optional[AgentReport]:
        """전체 파이프라인 실행 (BaseAgent.run() 오버라이드)"""

        self._report_type = report_type
        logger.info(f"=== CommoditiesAgent 실행: report_type={report_type} ===")

        try:
            # 1. 데이터 수집
            raw_data = await self.fetch_data()

            # 2. 분석
            report = await self.analyze(raw_data)

            # 3. 검증
            report.validate()

            # 4. 저장
            if report_type == "daily":
                save_daily_report(report, raw_data)
            elif report_type == "weekly":
                save_weekly_report(report)
            else:
                save_daily_report(report, raw_data)

            # 5. 텔레그램 전송
            if send_telegram:
                try:
                    await self._send_telegram(report, report_type)
                except Exception as e:
                    logger.error(f"텔레그램 전송 실패: {e}")

            logger.info(f"=== CommoditiesAgent 완료: {report.sentiment} (conf={report.confidence}) ===")
            return report

        except Exception as e:
            logger.error(f"CommoditiesAgent 실행 실패: {e}", exc_info=True)
            return None

    async def _send_telegram(self, report: AgentReport, report_type: str = "daily") -> None:
        """텍스트 리포트 + HTML 파일 첨부 전송."""
        from shared.telegram_client import send_report as tg_send, send_document as tg_doc
        from pathlib import Path as _Path

        # 1) 텍스트 메시지
        try:
            await tg_send(report)
        except Exception as e:
            logger.warning(f"텔레그램 텍스트 전송 실패: {e}")

        # 2) HTML 파일 첨부
        if report_type == "daily":
            try:
                html_path = _Path("outputs") / "daily" / today_str() / "commodities_report.html"
                if html_path.exists():
                    caption = f"🛢️ 원자재 리포트 {today_str()} — 상세 HTML"
                    await tg_doc(str(html_path), caption=caption)
                else:
                    logger.warning(f"HTML 파일 없음 — 첨부 생략: {html_path}")
            except Exception as e:
                logger.warning(f"텔레그램 HTML 첨부 실패: {e}")

    def run_sync(self, report_type: str = "daily", send_telegram: bool = True):
        """동기 실행 래퍼"""
        return asyncio.run(self.run(report_type, send_telegram))


# ──────────────────────────────────────────
# CLI 지원
# ──────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Commodities Agent CLI")
    parser.add_argument(
        "--type", "-t",
        choices=["daily", "weekly", "monthly"],
        default="daily",
        help="리포트 유형 (default: daily)",
    )
    parser.add_argument(
        "--no-tg",
        action="store_true",
        help="텔레그램 전송 비활성화",
    )

    args = parser.parse_args()

    agent = CommoditiesAgent()
    report = agent.run_sync(
        report_type=args.type,
        send_telegram=not args.no_tg,
    )

    if report:
        print(f"\n✅ 완료: {report.agent_id} / {report.report_type}")
        print(f"   Sentiment: {report.sentiment}")
        print(f"   Confidence: {report.confidence}")
        print(f"   Summary: {report.summary}")
    else:
        print("\n❌ 실패: 리포트 생성 불가")
