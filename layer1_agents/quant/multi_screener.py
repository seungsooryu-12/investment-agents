"""
layer1_agents/quant/multi_screener.py
멀티 전략 스크리닝 엔진 — 전략 등록·실행·결과 집계.

설계 원칙
---------
- ACTIVE_STRATEGIES 리스트에 전략 인스턴스를 추가하기만 하면 자동으로 실행.
- NEEDS_ATH=True 전략은 2-pass 최적화:
    1차: ATH 제외 조건만 빠르게 계산
    2차: 1차 통과 종목만 ATH 수집 후 최종 판정
- KR 전용 (국내 주식만 스크리닝). US 추가 시 fetcher 결과와 연동.

새 전략 추가 방법
-----------------
  1. strategies/strategy_N.py 작성 (BaseStrategy 상속)
  2. 이 파일 ACTIVE_STRATEGIES 에 Strategy_N() 인스턴스 추가
  3. 끝. (formatter, agent 변경 불필요)

실행:
  python -m layer1_agents.quant.multi_screener  # 단독 테스트
"""

from __future__ import annotations

import asyncio
import traceback
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from layer1_agents.quant.strategies.base_strategy import BaseStrategy, StrategyResult
from layer1_agents.quant.strategies.strategy_1 import Strategy1

try:
    from shared.utils import get_logger
    logger = get_logger("quant.multi_screener")
except Exception:
    import logging
    logger = logging.getLogger("quant.multi_screener")
    if not logger.handlers:
        logging.basicConfig(level=logging.INFO,
                            format="%(asctime)s [%(levelname)s] %(message)s")


# ─────────────────────────────────────────────────
# ✅ 활성화 전략 목록 — 여기에만 추가하면 됩니다
# ─────────────────────────────────────────────────

ACTIVE_STRATEGIES: list[BaseStrategy] = [
    Strategy1(),
    # Strategy2(),   # ← 2번째 전략 추가 시 주석 해제
    # Strategy3(),   # ← 3번째 전략 추가 시 주석 해제
]


# ─────────────────────────────────────────────────
# 집계 결과 타입
# ─────────────────────────────────────────────────

@dataclass
class MultiScreeningReport:
    """전체 전략 스크리닝 결과 집계."""
    trading_date: str                                      # "YYYY-MM-DD"
    trading_day:  str                                      # "YYYYMMDD"
    kr_universe_count: int = 0
    elapsed_sec: float = 0.0

    # 전략별 전체 결과 (통과/미통과 포함)
    by_strategy: dict[str, list[StrategyResult]] = field(default_factory=dict)

    @property
    def all_passed(self) -> list[StrategyResult]:
        """모든 전략의 통과 종목 합산 (중복 있을 수 있음)."""
        return [r for results in self.by_strategy.values() for r in results if r.passed]

    @property
    def kr_passed(self) -> list[StrategyResult]:
        return [r for r in self.all_passed if r.market == "KR"]

    @property
    def us_passed(self) -> list[StrategyResult]:
        return [r for r in self.all_passed if r.market == "US"]

    def passed_by_strategy(self, strategy_id: str) -> list[StrategyResult]:
        return [r for r in self.by_strategy.get(strategy_id, []) if r.passed]

    def strategy_summary(self) -> dict[str, int]:
        """전략별 통과 종목 수 요약."""
        return {
            sid: len([r for r in results if r.passed])
            for sid, results in self.by_strategy.items()
        }


# ─────────────────────────────────────────────────
# 멀티 전략 스크리닝 엔진
# ─────────────────────────────────────────────────

class MultiStrategyScreener:
    """
    등록된 모든 전략을 순서대로 실행하고 결과를 집계한다.

    ATH 최적화:
      - NEEDS_ATH=True 전략은 1차(ATH 미포함)로 필터링 후
        2차에서 ATH 수집 → 최종 C4 적용.
      - ATH 수집 비용(KIS API 10년 이력 조회)을 1차 통과 종목에만 집중.
    """

    def __init__(self, strategies: Optional[list[BaseStrategy]] = None) -> None:
        self.strategies = strategies or ACTIVE_STRATEGIES

    async def run_kr(
        self,
        kr_data: dict[str, dict],
        trading_day: str,
    ) -> MultiScreeningReport:
        """
        국내(KR) 전종목 × 전전략 스크리닝.

        Args:
            kr_data: {ticker: {"name", "market_cap", "market", "df": DataFrame, "exchange": ...}}
            trading_day: "YYYYMMDD"

        Returns:
            MultiScreeningReport
        """
        import time
        t0 = time.time()

        trading_date = (
            f"{trading_day[:4]}-{trading_day[4:6]}-{trading_day[6:]}"
            if len(trading_day) == 8 else trading_day
        )

        report = MultiScreeningReport(
            trading_date=trading_date,
            trading_day=trading_day,
            kr_universe_count=len(kr_data),
        )

        for strategy in self.strategies:
            try:
                results = await self._run_strategy_kr(strategy, kr_data, trading_day)
                report.by_strategy[strategy.STRATEGY_ID] = results

                passed_n = sum(1 for r in results if r.passed)
                logger.info(
                    f"[{strategy.STRATEGY_ID}] {strategy.STRATEGY_NAME} — "
                    f"KR {len(kr_data)}종목 → {passed_n}종목 통과"
                )
            except Exception:
                logger.error(
                    f"[{strategy.STRATEGY_ID}] 전략 실행 오류\n{traceback.format_exc()}"
                )
                report.by_strategy[strategy.STRATEGY_ID] = []

        report.elapsed_sec = round(time.time() - t0, 1)

        total_passed = sum(report.strategy_summary().values())
        logger.info(
            f"MultiScreeningReport — "
            f"KR {len(kr_data)}종목, 총 통과 {total_passed}건, "
            f"{report.elapsed_sec}초"
        )
        return report

    async def _run_strategy_kr(
        self,
        strategy: BaseStrategy,
        kr_data: dict[str, dict],
        trading_day: str,
    ) -> list[StrategyResult]:
        """
        단일 전략 × KR 전종목 스크리닝.
        NEEDS_ATH=True 전략은 2-pass 처리.
        """
        if not strategy.NEEDS_ATH:
            return self._screen_pass1_only(strategy, kr_data)

        # ── 2-pass: ATH 최적화 ────────────────────
        return await self._screen_with_ath_kr(strategy, kr_data, trading_day)

    def _screen_pass1_only(
        self,
        strategy: BaseStrategy,
        kr_data: dict[str, dict],
    ) -> list[StrategyResult]:
        """ATH 불필요 전략: 단순 1-pass 스크리닝."""
        results: list[StrategyResult] = []
        for ticker, info in kr_data.items():
            try:
                r = strategy.screen(
                    ticker=ticker,
                    name=info.get("name", ticker),
                    market="KR",
                    df=info["df"],
                    market_cap=float(info.get("market_cap", 0)),
                    ath=0.0,
                )
                results.append(r)
            except Exception:
                logger.debug(
                    f"[{strategy.STRATEGY_ID}] {ticker} 스크리닝 오류: "
                    f"{traceback.format_exc()}"
                )
        return results

    async def _screen_with_ath_kr(
        self,
        strategy: Strategy1,    # type: ignore[override]
        kr_data: dict[str, dict],
        trading_day: str,
    ) -> list[StrategyResult]:
        """
        2-pass 스크리닝:
          1차: ATH 제외 조건 (strategy.screen_without_ath)
          2차: 1차 통과 종목만 ATH 수집 → strategy.apply_ath
        """
        from layer1_agents.quant.fetcher import fetch_ath_kr

        # ── 1차 패스 ──────────────────────────────
        pre_pass: list[StrategyResult] = []
        failed:   list[StrategyResult] = []

        for ticker, info in kr_data.items():
            try:
                # strategy_1 전용 메서드 (ATH 제외)
                if hasattr(strategy, "screen_without_ath"):
                    r = strategy.screen_without_ath(
                        ticker=ticker,
                        name=info.get("name", ticker),
                        market="KR",
                        df=info["df"],
                        market_cap=float(info.get("market_cap", 0)),
                    )
                else:
                    r = strategy.screen(
                        ticker=ticker,
                        name=info.get("name", ticker),
                        market="KR",
                        df=info["df"],
                        market_cap=float(info.get("market_cap", 0)),
                        ath=0.0,
                    )

                # NEEDS_ATH 전략에서 C4 미포함 시 통과 기준:
                # 나머지 조건(C1,C2,C3,C5,C6) 전부 통과
                non_ath_conditions = {k: v for k, v in r.conditions.items() if k != "C4"}
                if all(c.passed for c in non_ath_conditions.values()) and len(non_ath_conditions) > 0:
                    pre_pass.append(r)
                else:
                    failed.append(r)
            except Exception:
                logger.debug(
                    f"[{strategy.STRATEGY_ID}] {ticker} 1차 스크리닝 오류: "
                    f"{traceback.format_exc()}"
                )

        logger.info(
            f"[{strategy.STRATEGY_ID}] 1차 패스 — "
            f"KR {len(kr_data)}종목 → {len(pre_pass)}종목 C4 대상"
        )

        if not pre_pass:
            # C4 없이 이미 failed → 그냥 반환
            return failed

        # ── 2차: ATH 수집 + C4 적용 ──────────────
        kr_tickers = [r.ticker for r in pre_pass]
        ath_map: dict[str, float] = {}
        try:
            ath_map = await fetch_ath_kr(kr_tickers, trading_day)
        except Exception:
            logger.error(f"[{strategy.STRATEGY_ID}] ATH 수집 실패\n{traceback.format_exc()}")

        final: list[StrategyResult] = list(failed)
        for r in pre_pass:
            ath = ath_map.get(r.ticker, 0.0)
            if hasattr(strategy, "apply_ath"):
                strategy.apply_ath(r, ath)
            else:
                # fallback: C4 직접 삽입
                from layer1_agents.quant.strategies.strategy_1 import c4_ath_proximity
                r.conditions["C4"] = c4_ath_proximity(r.close, ath)
                r.passed_count     = sum(1 for c in r.conditions.values() if c.passed)
                r.total_conditions = len(r.conditions)
                r.passed = (r.passed_count == r.total_conditions)
            final.append(r)

        # 통과 종목 우선, 조건 통과 수 내림차순 정렬
        final.sort(key=lambda x: (not x.passed, -x.passed_count))
        return final


# ─────────────────────────────────────────────────
# CLI 단독 테스트
# ─────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    from pathlib import Path

    root = Path(__file__).parent.parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from dotenv import load_dotenv
    load_dotenv(root / ".env")

    async def _test() -> None:
        from layer1_agents.quant.kis_fetcher import collect_kr_data

        print("KR 데이터 수집 중 (시총 ≥ 1조)...")
        kr_raw = await collect_kr_data(
            min_cap_krw=1_000_000_000_000,
            lookback_days=252,
        )
        if not kr_raw:
            print("❌ KR 데이터 수집 실패 (.env 파일의 KIS_APP_KEY 확인)")
            sys.exit(1)

        trading_day = kr_raw.get("trading_day", "")
        kr_data: dict[str, dict] = {}
        for ticker, info in kr_raw.get("universe", {}).items():
            df = kr_raw.get("ohlcv", {}).get(ticker)
            if df is not None and not df.empty:
                kr_data[ticker] = {**info, "df": df}

        print(f"유니버스: {len(kr_data)}종목 (기준일: {trading_day})")

        screener = MultiStrategyScreener()
        report   = await screener.run_kr(kr_data, trading_day)

        print("\n" + "=" * 60)
        for sid, results in report.by_strategy.items():
            passed = [r for r in results if r.passed]
            print(f"\n[{sid}] 통과 종목 ({len(passed)}개):")
            for r in passed[:10]:
                print(f"  {r.name} ({r.ticker}) | {r.price_str()} | {r.market_cap_str()}")
                print(f"  {r.condition_emoji_line()}")
            if len(passed) > 10:
                print(f"  ...외 {len(passed)-10}종목")
        print("=" * 60)

    asyncio.run(_test())
