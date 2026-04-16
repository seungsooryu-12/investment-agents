"""
layer1_agents/industrials/collectors/yfinance_collector.py

산업재 에이전트 — yfinance 주가 데이터 수집기

수집 대상:
  - 6개 테마별 한국·미국·유럽 종목
  - 섹터 벤치마크 ETF
  - 글로벌 매크로 지표 (구리, 원유, 금리)
"""
from __future__ import annotations

import asyncio
import traceback
from datetime import datetime, timedelta
from typing import Any

import yfinance as yf

from shared.utils import get_logger, today_str
from layer1_agents.industrials.config.industrials_config import (
    THEMES,
    SECTOR_BENCHMARKS,
    GLOBAL_INDICATORS,
    YF_PERIOD_MAP,
    get_all_tickers,
    get_ticker_meta,
)

logger = get_logger("industrials.collectors.yfinance")


class IndustrialsYfinanceCollector:
    """산업재 전 종목 + 벤치마크 yfinance 수집기"""

    def __init__(self) -> None:
        self._ticker_meta = get_ticker_meta()

    # ──────────────────────────────────────────
    # 퍼블릭 진입점
    # ──────────────────────────────────────────

    async def fetch_all(self, report_type: str = "daily") -> dict[str, Any]:
        """
        전체 산업재 종목 데이터를 비동기 병렬 수집.

        반환 구조:
        {
          "themes": {
            "defense": {"tickers": {...}, "summary": {...}},
            "shipbuilding": {...},
            ...
          },
          "benchmarks": {...},
          "macro_indicators": {...},
          "top_movers": {"gainers": [...], "losers": [...]},
          "meta": {"fetch_date": ..., "report_type": ...}
        }
        """
        cfg = YF_PERIOD_MAP.get(report_type, YF_PERIOD_MAP["daily"])
        period, interval = cfg["period"], cfg["interval"]

        logger.info(f"yfinance 수집 시작 — type={report_type}, period={period}")

        # ── 병렬 수집 ──────────────────────────
        tasks = [
            self._fetch_themes(period, interval),
            self._fetch_benchmarks(period, interval),
            self._fetch_macro(period, interval),
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        themes_data    = results[0] if not isinstance(results[0], Exception) else {}
        benchmarks     = results[1] if not isinstance(results[1], Exception) else {}
        macro_data     = results[2] if not isinstance(results[2], Exception) else {}

        # ── 상승/하락 종목 추출 ─────────────────
        top_movers = self._calc_top_movers(themes_data)

        total = sum(
            len(td.get("tickers", {})) for td in themes_data.values()
        )
        logger.info(f"yfinance 수집 완료 — 총 {total}종목")

        return {
            "themes":          themes_data,
            "benchmarks":      benchmarks,
            "macro_indicators": macro_data,
            "top_movers":      top_movers,
            "meta": {
                "fetch_date":  today_str(),
                "report_type": report_type,
                "period":      period,
            },
        }

    # ──────────────────────────────────────────
    # 테마별 수집
    # ──────────────────────────────────────────

    async def _fetch_themes(
        self, period: str, interval: str
    ) -> dict[str, Any]:
        """6개 테마 동시 수집"""
        tasks = {
            theme_id: self._fetch_theme(theme_id, theme_data, period, interval)
            for theme_id, theme_data in THEMES.items()
        }
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)
        return {
            theme_id: (r if not isinstance(r, Exception) else {})
            for theme_id, r in zip(tasks.keys(), results)
        }

    async def _fetch_theme(
        self,
        theme_id: str,
        theme_data: dict,
        period: str,
        interval: str,
    ) -> dict[str, Any]:
        """단일 테마의 모든 티커 수집"""
        tickers: dict[str, Any] = {}

        # 모든 지역 티커 수집
        all_items = []
        for key in ("tickers_kr", "tickers_us", "tickers_eu", "tickers_intl"):
            all_items.extend(theme_data.get(key, []))

        tasks = [
            self._fetch_single(item["ticker"], period, interval)
            for item in all_items
        ]
        raw_results = await asyncio.gather(*tasks, return_exceptions=True)

        for item, result in zip(all_items, raw_results):
            if isinstance(result, Exception):
                logger.debug(f"[{theme_id}] {item['ticker']} 수집 실패: {result}")
                continue
            if result:
                tickers[item["ticker"]] = {
                    **result,
                    "name":    item["name"],
                    "segment": item.get("segment", ""),
                }

        # 테마 요약 계산
        summary = self._calc_theme_summary(tickers)

        return {
            "label":   theme_data["label"],
            "tickers": tickers,
            "summary": summary,
        }

    async def _fetch_single(
        self, ticker: str, period: str, interval: str
    ) -> dict[str, Any] | None:
        """단일 티커 수집 (run_in_executor로 동기 yfinance 래핑)"""
        loop = asyncio.get_event_loop()
        try:
            result = await loop.run_in_executor(
                None,
                lambda: self._sync_fetch(ticker, period, interval)
            )
            return result
        except Exception as e:
            logger.debug(f"yfinance {ticker} 실패: {e}")
            return None

    def _sync_fetch(
        self, ticker: str, period: str, interval: str
    ) -> dict[str, Any] | None:
        """동기 yfinance 수집"""
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(period=period, interval=interval, timeout=10)
            if hist.empty:
                return None

            closes = hist["Close"].dropna().tolist()
            volumes = hist["Volume"].dropna().tolist()
            dates   = [str(d.date()) for d in hist.index]

            if not closes:
                return None

            latest      = closes[-1]
            prev        = closes[-2] if len(closes) >= 2 else closes[-1]
            chg_1d      = (latest - prev) / prev * 100 if prev else 0.0
            start_5d    = closes[-min(5, len(closes))]
            chg_5d      = (latest - start_5d) / start_5d * 100 if start_5d else 0.0
            start_20d   = closes[-min(20, len(closes))]
            chg_20d     = (latest - start_20d) / start_20d * 100 if start_20d else 0.0

            # 52주 고저 (추가 정보)
            info = {}
            try:
                info = tk.fast_info
            except Exception:
                pass

            return {
                "ticker":      ticker,
                "closes":      closes,
                "volumes":     volumes,
                "dates":       dates,
                "latest_close": round(latest, 4),
                "latest_date": dates[-1] if dates else "",
                "chg_1d_pct":  round(chg_1d,  2),
                "chg_5d_pct":  round(chg_5d,  2),
                "chg_20d_pct": round(chg_20d, 2),
                "52w_high":    getattr(info, "year_high",  None),
                "52w_low":     getattr(info, "year_low",   None),
                "market_cap":  getattr(info, "market_cap", None),
            }
        except Exception:
            logger.debug(f"_sync_fetch({ticker}) 오류\n{traceback.format_exc()}")
            return None

    # ──────────────────────────────────────────
    # 벤치마크 / 매크로 수집
    # ──────────────────────────────────────────

    async def _fetch_benchmarks(
        self, period: str, interval: str
    ) -> dict[str, Any]:
        """섹터 벤치마크 ETF"""
        tasks = [
            self._fetch_single(b["ticker"], period, interval)
            for b in SECTOR_BENCHMARKS
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        out = {}
        for b, r in zip(SECTOR_BENCHMARKS, results):
            if r and not isinstance(r, Exception):
                out[b["ticker"]] = {**r, "name": b["name"]}
        return out

    async def _fetch_macro(
        self, period: str, interval: str
    ) -> dict[str, Any]:
        """구리, 원유, 금리 등 매크로 지표"""
        tasks = [
            self._fetch_single(g["ticker"], period, interval)
            for g in GLOBAL_INDICATORS
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        out = {}
        for g, r in zip(GLOBAL_INDICATORS, results):
            if r and not isinstance(r, Exception):
                out[g["ticker"]] = {**r, "name": g["name"]}
        return out

    # ──────────────────────────────────────────
    # 분석 유틸
    # ──────────────────────────────────────────

    def _calc_theme_summary(self, tickers: dict[str, Any]) -> dict[str, Any]:
        """테마 내 종목들의 평균 수익률·등락 집계"""
        if not tickers:
            return {}

        valid = [v for v in tickers.values() if isinstance(v.get("chg_1d_pct"), float)]
        if not valid:
            return {}

        changes = [v["chg_1d_pct"] for v in valid]
        avg_chg = sum(changes) / len(changes)

        gainers = sorted(
            [(v["ticker"], v["chg_1d_pct"], v["name"]) for v in valid if v["chg_1d_pct"] > 0],
            key=lambda x: -x[1],
        )[:3]
        losers = sorted(
            [(v["ticker"], v["chg_1d_pct"], v["name"]) for v in valid if v["chg_1d_pct"] < 0],
            key=lambda x: x[1],
        )[:3]

        return {
            "avg_chg_1d_pct":   round(avg_chg, 2),
            "gainers_count":    sum(1 for c in changes if c > 0),
            "losers_count":     sum(1 for c in changes if c < 0),
            "top_gainers":      [{"ticker": t, "chg": c, "name": n} for t, c, n in gainers],
            "top_losers":       [{"ticker": t, "chg": c, "name": n} for t, c, n in losers],
            "ticker_count":     len(valid),
        }

    def _calc_top_movers(
        self, themes_data: dict[str, Any]
    ) -> dict[str, list[dict]]:
        """전체 종목 중 상위 등락 종목 추출"""
        all_stocks: list[dict] = []

        for theme_id, theme_val in themes_data.items():
            for ticker, data in theme_val.get("tickers", {}).items():
                if isinstance(data.get("chg_1d_pct"), float):
                    all_stocks.append({
                        "ticker":     ticker,
                        "name":       data.get("name", ""),
                        "theme":      THEMES.get(theme_id, {}).get("label", ""),
                        "chg_1d_pct": data["chg_1d_pct"],
                        "chg_5d_pct": data.get("chg_5d_pct", 0.0),
                        "latest_close": data.get("latest_close"),
                    })

        gainers = sorted(all_stocks, key=lambda x: -x["chg_1d_pct"])[:5]
        losers  = sorted(all_stocks, key=lambda x:  x["chg_1d_pct"])[:5]

        return {"gainers": gainers, "losers": losers}
