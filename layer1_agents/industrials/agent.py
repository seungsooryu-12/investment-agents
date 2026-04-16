"""
layer1_agents/industrials/agent.py

산업재 분석 에이전트 — BaseAgent 상속

담당 테마 (6개):
  ① 방산 (Defense)           — NATO 지출, K-방산 수출, 무인기
  ② 조선 (Shipbuilding)      — LNG선 사이클, 친환경 선박, 군함
  ③ 우주·항공 (Aerospace)    — 상업 우주, SAR위성, AAM
  ④ 산업기계 (Machinery)     — 건설장비, 산업자동화, 리쇼어링
  ⑤ 철강·소재 (Steel)        — 인프라 수요, 그린스틸
  ⑥ 원전·에너지인프라 (Nuclear) — AI 전력, SMR, 전력망

수집: yfinance(80+ 종목) + RSS 뉴스 + FRED + 방산·조선 수주 공시
분석: Claude AI — 트렌드 분석 + 투자 아이디어 + 테마별 섹터 로테이션
보고: 일간/주간/월간 AgentReport → JSON 저장 → 텔레그램 전송
"""

from __future__ import annotations

# ── 직접 실행 시 프로젝트 루트를 PYTHONPATH에 추가 ──────────────
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
# ────────────────────────────────────────────────────────────────

import asyncio
import traceback
from typing import Any, Optional

from dotenv import load_dotenv

from shared.base_agent import BaseAgent
from shared.claude_client import ClaudeClient
from shared.schema import AgentReport, ReportType, Sentiment
from shared.telegram_client import send_report as tg_send_report, send_document as tg_send_document
from shared.utils import get_logger, now_iso, period_label, save_report_json, today_str

from layer1_agents.industrials.fetcher import fetch_all
from layer1_agents.industrials.analyzer.claude_engine import IndustrialsClaudeEngine
from layer1_agents.industrials.reporter.report_builder import (
    enrich_report,
    save_report,
    IndustrialsTelegramFormatter,
)
from layer1_agents.industrials.config.industrials_config import THEMES

load_dotenv()

logger = get_logger("agent.industrials")


class IndustrialsAgent(BaseAgent):
    """
    산업재 분석 에이전트.

    방산·조선·우주·기계·철강·원전 6개 테마를 통합 분석하여
    트렌드 기반 투자 아이디어와 섹터 로테이션 신호를 제공한다.
    """

    AGENT_ID = "industrials"

    def __init__(self) -> None:
        super().__init__()
        self._report_type: str = "daily"
        self._claude      = IndustrialsClaudeEngine(ClaudeClient())
        self._tg_fmt      = IndustrialsTelegramFormatter()
        self._analysis_cache: dict[str, Any] = {}
        self._html_path: Optional[Path] = None
        logger.info("IndustrialsAgent 초기화 완료")

    # ──────────────────────────────────────────
    # BaseAgent 추상 메서드 구현
    # ──────────────────────────────────────────

    async def fetch_data(self) -> dict[str, Any]:
        """산업재 전체 데이터 수집 — fetcher.fetch_all() 위임"""
        return await fetch_all(report_type=self._report_type)

    async def analyze(self, raw_data: dict[str, Any]) -> AgentReport:
        """수집 데이터 → Claude 분석 → AgentReport"""
        report_type_str = raw_data.get("meta", {}).get("report_type", "daily")

        # ── Claude 분석 ──────────────────────────
        report = await self._claude.analyze(raw_data, report_type_str)

        # ── 시장 데이터 보강 ─────────────────────
        report = enrich_report(report, raw_data, report_type_str)

        # ── 텔레그램 메시지 보강 ─────────────────
        if not report.telegram_summary:
            report.telegram_summary = self._tg_fmt.format(
                report, raw_data, report_type_str
            )
        else:
            report.telegram_summary = self._tg_fmt._enrich_tg_summary(
                report, raw_data
            )

        # 분석 캐시 저장 (save_report에서 재활용)
        self._analysis_cache = report.raw_data or {}

        return report

    # ──────────────────────────────────────────
    # run() 오버라이드 — 출력 강화
    # ──────────────────────────────────────────

    async def run(
        self,
        report_type: str = "daily",
        send_telegram: bool = True,
    ) -> Optional[AgentReport]:
        """
        수집 → 분석 → 저장 → 텔레그램 파이프라인
        """
        self._report_type = report_type
        self._analysis_cache = {}

        logger.info(f"[industrials] run() 시작 — report_type={report_type}")

        # ── Step 1: 데이터 수집 ─────────────────
        try:
            print(f"[1/4] 📡 산업재 데이터 수집 중... (방산·조선·우주·기계·철강·원전)")
            raw_data = await fetch_all(report_type=report_type)
            raw_data.setdefault("meta", {})["report_type"] = report_type

            # 수집 현황 출력
            market = raw_data.get("market", {})
            total_tickers = sum(
                len(tv.get("tickers", {}))
                for tv in market.get("themes", {}).values()
                if isinstance(tv, dict)
            )
            news_count = raw_data.get("news", {}).get("counts", {}).get("total", 0)
            print(
                f"     ✓ 종목 {total_tickers}개, 뉴스 {news_count}건 수집 완료"
            )
        except Exception:
            logger.error(f"[industrials] fetch_all() 실패\n{traceback.format_exc()}")
            return None

        # ── Step 2: 분석 ────────────────────────
        try:
            print(f"[2/4] 🧠 Claude AI 분석 중... (30~60초 소요)")
            report = await self.analyze(raw_data)
            report.agent_id    = self.AGENT_ID
            report.report_type = ReportType(report_type)
            report.period      = report.period or period_label(report_type)
            report.timestamp   = now_iso()
        except Exception:
            logger.error(f"[industrials] analyze() 실패\n{traceback.format_exc()}")
            return None

        # ── Step 3: 저장 ────────────────────────
        try:
            print(f"[3/4] 💾 리포트 저장 중... (JSON + HTML)")
            save_report(report, raw_data, self._analysis_cache)
            # HTML 경로 캐시 (텔레그램 첨부 전송용)
            self._html_path = self._resolve_html_path(report_type)
        except Exception:
            logger.error(f"[industrials] 저장 실패\n{traceback.format_exc()}")
            self._html_path = None

        # ── Step 4: 텔레그램 ────────────────────
        print(
            f"[4/4] 📨 텔레그램 전송 중... (텍스트 + HTML 첨부)"
            if send_telegram else "[4/4] 텔레그램 전송 스킵"
        )
        if send_telegram:
            await self._send_telegram(report)

        # ── 완료 출력 ───────────────────────────
        self._print_summary(report, raw_data)
        self._last_report = report
        return report

    # ──────────────────────────────────────────
    # 텔레그램 전송 오버라이드 (텍스트 + HTML 첨부)
    # ──────────────────────────────────────────

    async def _send_telegram(self, report: AgentReport) -> None:
        """텍스트 리포트 먼저 전송 후 HTML 파일 첨부 전송"""
        # ① 텍스트 메시지 전송
        try:
            await tg_send_report(report)
            logger.info("[industrials] 텔레그램 텍스트 전송 완료")
        except Exception as e:
            logger.warning(f"[industrials] 텔레그램 텍스트 전송 실패: {e}")

        # ② HTML 파일 첨부 전송
        if self._html_path and self._html_path.exists():
            try:
                caption = (
                    f"🏭 산업재 리포트 {today_str()} "
                    f"({report.report_type.value.upper()}) — "
                    f"방산·조선·우주·기계·철강·원전 상세 분석"
                )
                await tg_send_document(str(self._html_path), caption=caption)
                logger.info(f"[industrials] HTML 첨부 전송 완료 → {self._html_path.name}")
            except Exception as e:
                logger.warning(f"[industrials] HTML 첨부 전송 실패: {e}")
        else:
            logger.debug(f"[industrials] HTML 파일 없음 — 첨부 스킵: {self._html_path}")

    def _resolve_html_path(self, report_type: str) -> Optional[Path]:
        """저장된 HTML 파일 경로 반환"""
        date     = today_str()
        html_path = Path("outputs") / report_type / date / "industrials_report.html"
        return html_path

    # ──────────────────────────────────────────
    # 출력 유틸
    # ──────────────────────────────────────────

    def _print_summary(
        self, report: AgentReport, raw_data: dict[str, Any]
    ) -> None:
        """터미널 결과 요약 출력"""
        print(f"\n✅ 산업재 에이전트 완료!")
        print(
            f"   심리: {report.sentiment.value.upper()}  "
            f"신뢰도: {report.confidence * 100:.0f}%  "
            f"투자아이디어: {len(report.investment_ideas)}개"
        )
        if report.summary:
            print(f"   요약: {report.summary[0]}")

        # 테마별 등락 요약
        market = raw_data.get("market", {})
        print("\n   테마별 등락:")
        emoji_map = {
            "defense":       "🔺방산",
            "shipbuilding":  "🚢조선",
            "aerospace":     "🚀우주",
            "machinery":     "⚙️기계",
            "steel":         "🏗️철강",
            "nuclear_energy": "☢️원전",
        }
        for theme_id, label in emoji_map.items():
            theme_val = market.get("themes", {}).get(theme_id, {})
            summary   = theme_val.get("summary", {}) if isinstance(theme_val, dict) else {}
            avg_chg   = summary.get("avg_chg_1d_pct")
            if avg_chg is not None:
                arr = "▲" if avg_chg > 0 else "▼" if avg_chg < 0 else "─"
                print(f"   {label}: {arr}{abs(avg_chg):.1f}%")

        # Top 투자 아이디어
        if report.investment_ideas:
            print("\n   💡 Top 투자 아이디어:")
            for idea in report.investment_ideas[:3]:
                dir_str = "LONG" if idea.direction == "long" else "SHORT" if idea.direction == "short" else "NEUTRAL"
                print(
                    f"   [{dir_str}] {idea.name}({idea.ticker}) "
                    f"— {idea.rationale[:70]}..."
                )

        # 핵심 리스크
        if report.risks:
            print(f"\n   ⚠️  리스크: {report.risks[0][:80]}")


# ══════════════════════════════════════════════
# CLI 직접 실행 지원
# ══════════════════════════════════════════════

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="산업재 에이전트 실행")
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

    agent  = IndustrialsAgent()
    report = asyncio.run(
        agent.run(report_type=args.type, send_telegram=not args.no_tg)
    )

    if report:
        print("\n" + "=" * 60)
        print("📄 AgentReport JSON 미리보기")
        print("=" * 60)
        # 투자 아이디어만 상세 출력
        d = report.to_dict()
        preview = {
            "summary":          d["summary"],
            "sentiment":        d["sentiment"],
            "confidence":       d["confidence"],
            "investment_ideas": d["investment_ideas"],
            "market_outlook":   d["market_outlook"],
            "risks":            d["risks"],
        }
        import json as _json
        print(_json.dumps(preview, ensure_ascii=False, indent=2))
    else:
        print("❌ 리포트 생성 실패")
