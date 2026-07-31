"""
layer1_agents/krx/agent.py
KRX 한국주식 7-Factor 스크리닝 에이전트.

■ 데이터 소스
  - 유니버스: FinanceDataReader StockListing('KRX') — 전종목 시가총액 1회 수집
  - OHLCV 이력: 한국투자증권 Open API FHKST03010100 (일별 시세, 260거래일)
  - 시총 기준: 5천억원 이상 (조건 ⑥)

■ .env 필수
  KIS_APP_KEY    = '앱키'
  KIS_APP_SECRET = '앱시크릿'
  KIS_MODE       = 'real'        # 실투자 (모의: 'virtual')
  TELEGRAM_BOT_TOKEN = '...'
  TELEGRAM_CHAT_ID   = '...'

■ 실행
  python -m layer1_agents.krx.agent          # 단독 테스트 (텔레그램 OFF)
  python main.py --agent krx --run daily     # 전체 파이프라인
"""

from __future__ import annotations

import asyncio
import sys
import traceback

from shared.base_agent import BaseAgent
from shared.schema import AgentReport
from shared.utils import get_logger

logger = get_logger("agent.krx")

_MIN_CAP_KRW = 500_000_000_000   # 5천억 원
_LOOKBACK    = 260                # 52주(252) + 여유 버퍼


class KRXAgent(BaseAgent):
    """
    KRX 7-Factor 스크리닝 에이전트 (규칙 기반, Claude 미사용).

    quant/kis_fetcher.collect_kr_data() 를 재사용하므로
    동일한 KIS API 키 설정이 필요하다.
    """

    AGENT_ID = "krx"

    async def fetch_data(self) -> dict:
        """
        KIS Open API + FinanceDataReader → 유니버스(시총 5천억↑) OHLCV 수집.

        반환 형식:
          {
            "universe":    {ticker: {name, market_cap, market, exchange}},
            "ohlcv":       {ticker: pd.DataFrame},
            "trading_day": "YYYYMMDD",
          }
        """
        from layer1_agents.quant.kis_fetcher import collect_kr_data
        return await collect_kr_data(
            min_cap_krw=_MIN_CAP_KRW,
            lookback_days=_LOOKBACK,
        )

    async def analyze(self, raw_data: dict) -> AgentReport:
        """7-Factor 스크리닝 실행 → AgentReport."""
        from layer1_agents.krx.screener import run_krx_screener
        from layer1_agents.krx.formatter import build_agent_report

        universe    = raw_data.get("universe", {})
        ohlcv       = raw_data.get("ohlcv", {})
        trading_day = raw_data.get("trading_day", "")

        if not universe or not ohlcv:
            logger.error("universe 또는 ohlcv 데이터 없음 — analyze 스킵")
            from shared.schema import Sentiment, MarketOutlook, ReportType
            from shared.utils import period_label
            return AgentReport(
                agent_id="krx",
                report_type=ReportType.DAILY,
                period=period_label("daily"),
                summary=["KRX 데이터 수집 실패로 스크리닝 불가"],
                sentiment=Sentiment.NEUTRAL,
                confidence=0.0,
                market_outlook=MarketOutlook(base="데이터 수집 실패", bull="", bear=""),
                telegram_summary="❌ KRX 스크리닝 실패 — KIS API 데이터 수집 오류",
            )

        screen_report = run_krx_screener(universe, ohlcv)
        screen_report.trading_date = (
            f"{trading_day[:4]}-{trading_day[4:6]}-{trading_day[6:]}"
            if len(trading_day) == 8 else trading_day
        )

        # 후속 텔레그램/HTML 처리를 위해 스크린 리포트 캐싱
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
        logger.info(f"[krx] run() 시작 — report_type={report_type}")

        # ── 데이터 수집 ───────────────────────────
        try:
            raw_data = await self.fetch_data()
        except Exception:
            logger.error(f"[krx] fetch_data() 실패\n{traceback.format_exc()}")
            return None

        # ── 분석 ──────────────────────────────────
        try:
            report = await self.analyze(raw_data)
        except Exception:
            logger.error(f"[krx] analyze() 실패\n{traceback.format_exc()}")
            return None

        if report is None:
            return None

        # ── JSON 저장 ──────────────────────────────
        from shared.utils import save_report_json
        try:
            path = save_report_json(self.AGENT_ID, report_type, report.to_dict())
            logger.info(f"[krx] 리포트 저장 완료 → {path}")
        except Exception:
            logger.warning(f"[krx] JSON 저장 실패\n{traceback.format_exc()}")

        # ── HTML 저장 ──────────────────────────────
        html_path = None
        screen_report = getattr(self, "_last_screen_report", None)
        if screen_report is not None:
            try:
                from layer1_agents.krx.formatter import save_html_report
                html_path = save_html_report(screen_report)
                if html_path:
                    logger.info(f"[krx] HTML 저장 완료 → {html_path}")
            except Exception:
                logger.warning(f"[krx] HTML 저장 실패\n{traceback.format_exc()}")

        # ── 텔레그램 전송 ──────────────────────────
        if send_telegram:
            await self._send_krx_telegram(report, html_path)

        self._last_report = report
        logger.info(f"[krx] run() 완료 — {report}")
        return report

    async def _send_krx_telegram(
        self,
        report: AgentReport,
        html_path=None,
    ) -> None:
        """전체 종목을 분할 메시지로 전송 + HTML 파일 첨부."""
        from shared.telegram_client import send_text, send_document

        try:
            screen_report = getattr(self, "_last_screen_report", None)
            if screen_report is not None:
                from layer1_agents.krx.formatter import build_telegram_messages
                messages = build_telegram_messages(screen_report)
            else:
                messages = [report.telegram_summary] if report.telegram_summary else []

            for i, msg in enumerate(messages, 1):
                if not msg:
                    continue
                ok = await send_text(msg, parse_mode="Markdown")
                if ok:
                    logger.info(f"[krx] 텔레그램 전송 완료 ({i}/{len(messages)})")
                else:
                    logger.warning(f"[krx] 텔레그램 전송 실패 ({i}/{len(messages)})")
                if i < len(messages):
                    await asyncio.sleep(0.5)
        except Exception:
            logger.error(f"[krx] 텔레그램 전송 실패\n{traceback.format_exc()}")

        # HTML 파일 첨부 전송
        if html_path and html_path.exists():
            try:
                from shared.utils import today_str
                caption = f"🇰🇷 KRX 7-Factor 스크리닝 {today_str()} — 전체 종목 HTML"
                await send_document(str(html_path), caption=caption)
                logger.info("[krx] 텔레그램 HTML 첨부 전송 완료")
            except Exception:
                logger.warning(f"[krx] HTML 첨부 전송 실패\n{traceback.format_exc()}")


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
        agent  = KRXAgent()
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
