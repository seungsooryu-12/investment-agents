"""
layer1_agents/macro/collectors/yfinance_collector.py

yfinance 기반 거시경제 시장 데이터 수집 모듈.

수집 대상:
    - 채권 ETF: TLT, IEF, SHY, HYG, LQD, TIP
    - 글로벌 ETF: EEM, VWO, EFA, FXI, EWJ, EWZ
    - 시장 ETF: SPY, QQQ, DIA, ^VIX
    - 환율 FX: USDKRW=X, USDJPY=X, EURUSD=X, DX-Y.NYB, USDCNH=X

파생 계산:
    - 전일 대비 수익률 (%)
    - N일 누적 수익률 (%)
    - 52주 고/저 대비 위치 (%)
"""

from __future__ import annotations

import asyncio
import traceback
from typing import Any

from shared.data_fetcher import fetch_yfinance
from shared.utils import get_logger

from layer1_agents.macro.config.macro_config import (
    BOND_ETF_TICKERS,
    ETF_PERIOD_BY_TYPE,
    FX_TICKERS,
    GLOBAL_ETF_TICKERS,
    MARKET_ETF_TICKERS,
)

logger = get_logger("macro.collectors.yfinance")


class MacroYfinanceCollector:
    """거시경제 ETF/FX 데이터 수집 클래스"""

    # ──────────────────────────────────────────
    # 수집
    # ──────────────────────────────────────────

    async def fetch_all(self, report_type: str = "daily") -> dict[str, Any]:
        """
        채권 ETF + 글로벌 ETF + 시장 ETF + FX 를 병렬 수집.

        Args:
            report_type: daily | weekly | monthly → 수집 기간 자동 결정

        Returns:
            {
              "bond_etf":    {ticker: {close, dates, ...}},
              "global_etf":  {ticker: {...}},
              "market_etf":  {ticker: {...}},
              "fx":          {ticker: {...}},
              "summary":     {ticker: {price, change_pct, 5d_return, 52w_pos}},
            }
        """
        period = ETF_PERIOD_BY_TYPE.get(report_type, "10d")
        # 52주 위치 계산을 위해 연간 데이터도 병행 수집
        period_1y = "1y"

        all_tickers = (
            BOND_ETF_TICKERS
            + GLOBAL_ETF_TICKERS
            + MARKET_ETF_TICKERS
            + FX_TICKERS
        )
        logger.info(f"ETF/FX 데이터 수집 시작 — {len(all_tickers)}개, period={period}")

        try:
            short_data, long_data = await asyncio.gather(
                fetch_yfinance(all_tickers, period=period, interval="1d"),
                fetch_yfinance(all_tickers, period=period_1y, interval="1d"),
                return_exceptions=True,
            )
        except Exception:
            logger.error(f"ETF 수집 실패\n{traceback.format_exc()}")
            return {}

        if isinstance(short_data, Exception):
            logger.error(f"단기 ETF 수집 실패: {short_data}")
            short_data = {}
        if isinstance(long_data, Exception):
            logger.warning(f"연간 ETF 수집 실패(52주 위치 불가): {long_data}")
            long_data = {}

        # 그룹 분류
        def _group(tickers: list[str]) -> dict[str, Any]:
            return {t: short_data.get(t) for t in tickers if short_data.get(t)}

        result: dict[str, Any] = {
            "bond_etf":   _group(BOND_ETF_TICKERS),
            "global_etf": _group(GLOBAL_ETF_TICKERS),
            "market_etf": _group(MARKET_ETF_TICKERS),
            "fx":         _group(FX_TICKERS),
        }

        # ── 요약 파생 지표 ────────────────────
        result["summary"] = self._build_summary(short_data, long_data, all_tickers)

        logger.info(
            f"ETF/FX 수집 완료 — "
            f"bond={len(result['bond_etf'])}, "
            f"global={len(result['global_etf'])}, "
            f"market={len(result['market_etf'])}, "
            f"fx={len(result['fx'])}"
        )
        return result

    # ──────────────────────────────────────────
    # 파생 지표 계산
    # ──────────────────────────────────────────

    def _build_summary(
        self,
        short_data: dict[str, Any],
        long_data:  dict[str, Any],
        tickers: list[str],
    ) -> dict[str, dict]:
        """
        각 티커의 요약 지표 딕셔너리 생성.

        {
          ticker: {
            "latest_close":  float,
            "latest_date":   str,
            "change_pct":    str,   # 전일 대비
            "5d_return":     str,   # 5일 수익률
            "52w_high_pos":  str,   # 52주 고점 대비 위치 (%)
          }
        }
        """
        summary: dict[str, dict] = {}
        for ticker in tickers:
            data = short_data.get(ticker)
            if not data or not data.get("close"):
                continue
            closes = data["close"]
            dates  = data.get("dates", [])
            yearly = long_data.get(ticker, {})

            summary[ticker] = {
                "latest_close": closes[-1] if closes else None,
                "latest_date":  dates[-1]  if dates  else None,
                "change_pct":   self._change_pct(closes),
                "5d_return":    self._n_day_return(closes, 5),
                "52w_high_pos": self._high_position(closes, yearly),
            }
        return summary

    @staticmethod
    def _change_pct(closes: list[float]) -> str:
        """전일 대비 변동률. e.g. '+1.23%'"""
        try:
            if len(closes) < 2 or closes[-2] == 0:
                return "N/A"
            pct  = (closes[-1] - closes[-2]) / closes[-2] * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.2f}%"
        except Exception:
            return "N/A"

    @staticmethod
    def _n_day_return(closes: list[float], n: int = 5) -> str:
        """최근 n일 누적 수익률. e.g. '-2.10%'"""
        try:
            if len(closes) < 2:
                return "N/A"
            start = closes[-min(n, len(closes))]
            if start == 0:
                return "N/A"
            pct  = (closes[-1] - start) / start * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.2f}%"
        except Exception:
            return "N/A"

    @staticmethod
    def _high_position(
        short_closes: list[float],
        yearly_data: dict[str, Any],
    ) -> str:
        """
        현재가가 52주 고점 대비 몇 % 수준인지 반환.
        e.g. '87.4% of 52w high'
        """
        try:
            yearly_closes = yearly_data.get("close", [])
            if not yearly_closes:
                return "N/A"
            high_52w = max(yearly_closes)
            if high_52w == 0:
                return "N/A"
            latest = short_closes[-1]
            pos = latest / high_52w * 100
            return f"{pos:.1f}% of 52w high"
        except Exception:
            return "N/A"
