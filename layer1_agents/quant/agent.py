"""
layer1_agents/quant/agent.py
퀀트 스크리닝 에이전트 (멀티 전략, KR 전용).

설계
----
- BaseAgent 상속 (fetch_data / analyze 구현)
- fetch_data: KIS API → KR 유니버스 + OHLCV 이력
- analyze:    MultiStrategyScreener → 전략별 스크리닝 → Telegram / AgentReport

실행:
  python -m layer1_agents.quant.agent            # 단독 테스트 (텔레그램 OFF)
  python main.py --agent quant --run daily        # 전체 파이프라인
"""

from __future__ import annotations

import asyncio
import sys
import traceback

from shared.base_agent import BaseAgent
from shared.schema import AgentReport
from shared.utils import get_logger

logger = get_logger("agent.quant")


class QuantAgent(BaseAgent):
    """
    퀀트 모멘텀 스크리닝 에이전트.

    - Claude API 미사용 (순수 규칙 기반)
    - 전략 추가: multi_screener.py의 ACTIVE_STRATEGIES 에 인스턴스만 추가
    """

    AGENT_ID = "quant"

    async def fetch_data(self) -> dict:
        """
        KIS Open API → KR 전종목 OHLCV 이력 수집.

        반환 형식:
          {
            "kr": {ticker: {"name", "market_cap", "market", "df", "exchange"}},
            "trading_day": "YYYYMMDD",
            "trading_date": "YYYY-MM-DD",
            "kr_universe_count": int,
            "elapsed_sec": float,
          }
        """
        from layer1_agents.quant.fetcher import fetch_all
        return await fetch_all(kr_only=True)

    async def analyze(self, raw_data: dict) -> AgentReport:
        """
        MultiStrategyScreener 실행 후 AgentReport 반환.
        """
        from layer1_agents.quant.multi_screener import MultiStrategyScreener
        from layer1_agents.quant.formatter import build_agent_report

        kr_data    = raw_data.get("kr", {})
        trading_day = raw_data.get("trading_day", "")

        if not kr_data or not trading_day:
            self.logger.error("kr_data 또는 trading_day 없음 — analyze 스킵")
            # 빈 리포트 반환 (파이프라인 중단 방지)
            from shared.schema import Sentiment, MarketOutlook, ReportType
            from shared.utils import period_label
            return AgentReport(
                agent_id="quant",
                report_type=ReportType.DAILY,
                period=period_label("daily"),
                summary=["KR 데이터 수집 실패로 스크리닝 불가"],
                sentiment=Sentiment.NEUTRAL,
                confidence=0.0,
                market_outlook=MarketOutlook(
                    base="데이터 수집 실패",
                    bull="",
                    bear="",
                ),
                telegram_summary="❌ 퀀트 스크리닝 실패 — KR 데이터 수집 오류",
            )

        screener = MultiStrategyScreener()
        screen_report = await screener.run_kr(
            kr_data=kr_data,
            trading_day=trading_day,
        )

        # elapsed_sec을 fetch + screen 합산으로 보정
        screen_report.elapsed_sec = round(
            raw_data.get("elapsed_sec", 0.0) + screen_report.elapsed_sec, 1
        )
        screen_report.kr_universe_count = raw_data.get("kr_universe_count", len(kr_data))

        # HTML 생성 및 분할 텔레그램 전송을 위해 screen_report 캐싱
        self._last_screen_report = screen_report

        return build_agent_report(screen_report)

    # ─────────────────────────────────────────────
    # run() 오버라이드 — HTML 저장 + 분할 텔레그램 전송
    # ─────────────────────────────────────────────

    async def run(
        self,
        report_type: str = "daily",
        send_telegram: bool = True,
    ) -> AgentReport | None:
        """
        BaseAgent.run() 오버라이드.

        추가 기능:
        1. HTML 리포트 저장 (quant_report.html)
        2. 텔레그램 메시지 분할 전송 (전체 종목, 4000자 단위)
        3. HTML 파일 텔레그램 첨부 전송
        """
        logger.info(f"[quant] run() 시작 — report_type={report_type}")

        # ── 데이터 수집 ───────────────────────────
        try:
            logger.info("[quant] fetch_data() 호출")
            raw_data = await self.fetch_data()
            logger.info(f"[quant] fetch_data() 완료 — 키 수: {len(raw_data)}")
        except Exception:
            logger.error(f"[quant] fetch_data() 실패\n{traceback.format_exc()}")
            return None

        # ── 분석 ──────────────────────────────────
        try:
            logger.info("[quant] analyze() 호출")
            report = await self.analyze(raw_data)
        except Exception:
            logger.error(f"[quant] analyze() 실패\n{traceback.format_exc()}")
            return None

        if report is None:
            logger.warning("[quant] analyze() 결과 없음")
            return None

        # ── JSON 저장 ──────────────────────────────
        from shared.utils import save_report_json
        try:
            path = save_report_json(self.AGENT_ID, report_type, report.to_dict())
            logger.info(f"[quant] 리포트 저장 완료 → {path}")
        except Exception:
            logger.error(f"[quant] JSON 저장 실패\n{traceback.format_exc()}")

        # ── HTML 저장 ──────────────────────────────
        html_path = None
        try:
            # analyze() 내부에서 생성된 MultiScreeningReport를 재활용하기 위해
            # screener를 다시 돌리지 않고 screen_report를 agent 내부에서 캐싱
            screen_report = getattr(self, "_last_screen_report", None)
            if screen_report is not None:
                from layer1_agents.quant.formatter import save_html_report
                html_path = save_html_report(screen_report)
                if html_path:
                    logger.info(f"[quant] HTML 저장 완료 → {html_path}")
            else:
                logger.warning("[quant] _last_screen_report 없음 — HTML 생략")
        except Exception:
            logger.warning(f"[quant] HTML 저장 실패\n{traceback.format_exc()}")

        # ── 텔레그램 전송 ──────────────────────────
        if send_telegram:
            await self._send_quant_telegram(report, html_path)

        self._last_report = report
        logger.info(f"[quant] run() 완료 — {report}")
        return report

    async def _send_quant_telegram(
        self,
        report: AgentReport,
        html_path=None,
    ) -> None:
        """전체 종목을 분할 메시지로 전송 + HTML 파일 첨부."""
        from shared.telegram_client import send_text, send_document

        try:
            screen_report = getattr(self, "_last_screen_report", None)
            if screen_report is not None:
                from layer1_agents.quant.formatter import build_telegram_messages
                messages = build_telegram_messages(screen_report)
            else:
                # fallback: AgentReport.telegram_summary 사용
                messages = [report.telegram_summary] if report.telegram_summary else []

            for i, msg in enumerate(messages, 1):
                if not msg:
                    continue
                ok = await send_text(msg, parse_mode="Markdown")
                if ok:
                    logger.info(f"[quant] 텔레그램 전송 완료 ({i}/{len(messages)})")
                else:
                    logger.warning(f"[quant] 텔레그램 전송 실패 ({i}/{len(messages)})")
                if i < len(messages):
                    await asyncio.sleep(0.5)

        except Exception:
            logger.error(f"[quant] 텔레그램 전송 실패\n{traceback.format_exc()}")

        # HTML 첨부
        if html_path and html_path.exists():
            try:
                from shared.utils import today_str
                caption = f"📊 퀀트 스크리닝 {today_str()} — 전체 종목 HTML"
                await send_document(str(html_path), caption=caption)
                logger.info("[quant] 텔레그램 HTML 첨부 전송 완료")
            except Exception:
                logger.warning(f"[quant] HTML 첨부 전송 실패\n{traceback.format_exc()}")


# ─────────────────────────────────────────────────
# CLI 단독 테스트
# ─────────────────────────────────────────────────

if __name__ == "__main__":
    from pathlib import Path

    root = Path(__file__).parent.parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from dotenv import load_dotenv
    load_dotenv(root / ".env")

    async def main() -> None:
        agent  = QuantAgent()
        report = await agent.run(report_type="daily", send_telegram=False)

        if report is None:
            sys.stdout.buffer.write(b"FAIL: screening failed\n")
            sys.exit(1)

        out = (
            "\n" + "=" * 70 + "\n"
            + report.telegram_summary
            + "\n" + "=" * 70 + "\n"
            + f"\nsentiment={report.sentiment.value} "
            + f"| confidence={report.confidence} "
            + f"| period={report.period}\n"
        )
        sys.stdout.buffer.write(out.encode("utf-8", errors="replace"))

    asyncio.run(main())
