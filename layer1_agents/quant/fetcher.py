"""
layer1_agents/quant/fetcher.py
퀀트 스크리닝 전체 데이터 수집 오케스트레이션.

기본값: KR 전용 (국내 주식만 수집).
US 데이터가 필요한 경우 fetch_all(kr_only=False) 로 호출.

KR 데이터 수집 흐름
-------------------
  1. FinanceDataReader (fdr) → KRX 전종목 시가총액 조회 (시총 ≥ 1조 필터)
  2. KIS Open API FHKST03010100 → KR OHLCV 252일 이력 (동시 5개)
  3. (C4 전략에서) KIS API → 역대 신고가 (10년 이력, 1차 통과 종목만)

ATH 캐싱
---------
  - fetch_ath_kr / fetch_ath_us 는 당일 캐시 (.cache/quant_ath_kr.json)
  - 동일 종목 중복 조회 방지
"""

from __future__ import annotations

import asyncio
import json
import time
import traceback
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd

try:
    from shared.utils import get_logger
    logger = get_logger("quant.fetcher")
except Exception:
    import logging
    logger = logging.getLogger("quant.fetcher")
    if not logger.handlers:
        logging.basicConfig(level=logging.INFO,
                            format="%(asctime)s [%(levelname)s] %(message)s")

_CACHE_DIR = Path(__file__).parent.parent.parent / ".cache"
_CACHE_DIR.mkdir(exist_ok=True)

YF_BATCH_SIZE = 500   # yfinance 배치 사이즈 (US 수집 시)


# ─────────────────────────────────────────────────
# ATH 캐시 헬퍼
# ─────────────────────────────────────────────────

def _load_ath_cache(cache_file: Path) -> dict:
    """오늘 날짜의 캐시만 유효."""
    if not cache_file.exists():
        return {}
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        if data.get("date") == date.today().isoformat():
            return data
    except Exception:
        pass
    return {}


def _save_ath_cache(cache_file: Path, values: dict) -> None:
    try:
        cache_file.write_text(
            json.dumps(
                {"date": date.today().isoformat(), "values": values},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except Exception:
        pass


# ─────────────────────────────────────────────────
# KR ATH 수집 (1차 통과 종목에만 호출)
# ─────────────────────────────────────────────────

async def fetch_ath_kr(
    tickers: list[str],
    trading_day: str,
    years: int = 10,
) -> dict[str, float]:
    """
    KR 역대 신고가 (KIS API, 10년 이력, 당일 캐시).

    multi_screener.py의 2-pass 최적화에서 1차 통과 종목에만 호출.
    """
    from layer1_agents.quant.kis_fetcher import fetch_kr_ath_batch

    cache_file = _CACHE_DIR / "quant_ath_kr.json"
    cached     = _load_ath_cache(cache_file)
    values     = dict(cached.get("values", {}))

    to_fetch = [t for t in tickers if t not in values]
    if to_fetch:
        logger.info(f"KR ATH 신규 수집: {len(to_fetch)}종목")
        new_ath = await fetch_kr_ath_batch(to_fetch, trading_day, years=years)
        values.update(new_ath)
        _save_ath_cache(cache_file, values)

    return {t: values[t] for t in tickers if t in values}


# ─────────────────────────────────────────────────
# US 수집 (선택적, kr_only=False 시 사용)
# ─────────────────────────────────────────────────

async def fetch_us_history(
    tickers: list[str],
    period: str = "2y",
) -> dict[str, pd.DataFrame]:
    """US OHLCV 이력 수집 (yfinance 배치)."""
    if not tickers:
        return {}

    logger.info(f"US OHLCV 수집 — {len(tickers)}종목, period={period}")
    loop   = asyncio.get_event_loop()
    result: dict[str, pd.DataFrame] = {}

    batches = [tickers[i:i + YF_BATCH_SIZE] for i in range(0, len(tickers), YF_BATCH_SIZE)]
    for i, batch in enumerate(batches):
        logger.info(f"US OHLCV 배치 {i+1}/{len(batches)} ({len(batch)}종목)...")
        try:
            batch_result = await loop.run_in_executor(
                None, _yf_download_batch, batch, period
            )
            result.update(batch_result)
        except Exception:
            logger.warning(f"US OHLCV 배치 {i+1} 실패\n{traceback.format_exc()}")

    logger.info(f"US OHLCV 완료 — {len(result)}종목")
    return result


def _yf_download_batch(tickers: list[str], period: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    if len(tickers) == 1:
        df = yf.download(tickers[0], period=period, interval="1d",
                         auto_adjust=True, progress=False)
        if df.empty:
            return {}
        df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(how="all")
        df.index = pd.to_datetime(df.index)
        return {tickers[0]: df} if not df.empty else {}

    df_all = yf.download(
        tickers=" ".join(tickers),
        period=period,
        interval="1d",
        group_by="ticker",
        auto_adjust=True,
        progress=False,
        threads=True,
    )
    if df_all.empty:
        return {}

    result: dict[str, pd.DataFrame] = {}
    for t in tickers:
        try:
            if hasattr(df_all.columns, "levels"):
                df = df_all[t].copy()
            else:
                df = df_all.copy()
            df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(how="all")
            df.index = pd.to_datetime(df.index)
            if not df.empty:
                result[t] = df
        except (KeyError, TypeError):
            pass
    return result


_yf_ath_sem = asyncio.Semaphore(10)


async def fetch_ath_us(tickers: list[str]) -> dict[str, float]:
    """US ATH (yfinance period='max', 당일 캐시)."""
    cache_file = _CACHE_DIR / "quant_ath_us.json"
    cached     = _load_ath_cache(cache_file)
    values     = dict(cached.get("values", {}))

    to_fetch = [t for t in tickers if t not in values]
    if to_fetch:
        tasks = [_fetch_one_ath_us(t) for t in to_fetch]
        pairs = await asyncio.gather(*tasks, return_exceptions=True)
        for item in pairs:
            if isinstance(item, Exception) or item is None:
                continue
            ticker, ath = item
            if ath and ath > 0:
                values[ticker] = ath
        _save_ath_cache(cache_file, values)

    return {t: values[t] for t in tickers if t in values}


async def _fetch_one_ath_us(ticker: str) -> Optional[tuple[str, float]]:
    async with _yf_ath_sem:
        loop = asyncio.get_event_loop()
        try:
            ath = await loop.run_in_executor(None, _yf_ticker_ath, ticker)
            return ticker, ath
        except Exception:
            return None


def _yf_ticker_ath(ticker: str) -> float:
    import yfinance as yf
    hist = yf.Ticker(ticker).history(period="max", auto_adjust=True)
    if hist.empty:
        return 0.0
    return float(hist["High"].max())


# ─────────────────────────────────────────────────
# 전체 수집 오케스트레이션
# ─────────────────────────────────────────────────

async def fetch_all(
    kr_only: bool = True,
    min_cap_krw: int = 1_000_000_000_000,
    lookback_days: int = 252,
) -> dict:
    """
    퀀트 스크리닝을 위한 전체 데이터 수집.

    Args:
        kr_only     : True(기본) = 국내 주식만 수집. False = KR+US 수집.
        min_cap_krw : 국내 시가총액 최소 기준 (기본 1조원)
        lookback_days: OHLCV 이력 수집 기간 (거래일 기준)

    Returns:
        {
          "kr":  {ticker: {"name", "market_cap", "market", "df": DataFrame, "exchange": str}},
          "us":  {ticker: {...}}  (kr_only=True 이면 빈 dict),
          "trading_date": "YYYY-MM-DD",
          "trading_day":  "YYYYMMDD",
          "kr_universe_count": int,
          "us_universe_count": int,
          "elapsed_sec": float,
        }
    실패 시 {} 반환.
    """
    from layer1_agents.quant.kis_fetcher import collect_kr_data, HAS_KIS

    if not HAS_KIS:
        logger.error(
            "KIS API 키 미설정 — 퀀트 스크리닝 불가.\n"
            ".env 파일에 아래 항목을 추가하세요:\n"
            "  KIS_APP_KEY    = '앱키'\n"
            "  KIS_APP_SECRET = '앱시크릿'\n"
            "  KIS_MODE       = 'real'"
        )
        return {}

    t0 = time.time()

    # ── KR 데이터 수집 ──────────────────────────
    if kr_only:
        kr_raw = await collect_kr_data(
            min_cap_krw=min_cap_krw,
            lookback_days=lookback_days,
        )
        us_universe: dict[str, dict] = {}
    else:
        # KR + US 병렬 수집
        # run_in_executor는 Future를 반환하므로 create_task 대신 직접 gather에 전달
        from layer1_agents.quant.universe import get_us_universe
        loop = asyncio.get_event_loop()
        kr_task = asyncio.create_task(
            collect_kr_data(min_cap_krw=min_cap_krw, lookback_days=lookback_days)
        )
        us_future = loop.run_in_executor(None, get_us_universe)
        kr_raw, us_universe = await asyncio.gather(kr_task, us_future)

    if not kr_raw:
        logger.error("KR 데이터 수집 실패")
        return {}

    trading_day  = kr_raw.get("trading_day", "")
    trading_date = (
        f"{trading_day[:4]}-{trading_day[4:6]}-{trading_day[6:]}"
        if len(trading_day) == 8 else ""
    )

    # KR 데이터 조합 (universe × ohlcv)
    kr_data: dict[str, dict] = {}
    kr_universe = kr_raw.get("universe", {})
    kr_ohlcv    = kr_raw.get("ohlcv", {})

    for ticker, info in kr_universe.items():
        df = kr_ohlcv.get(ticker)
        if df is not None and not df.empty:
            kr_data[ticker] = {**info, "df": df}

    logger.info(
        f"KR 데이터 조합 완료 — {len(kr_data)}/{len(kr_universe)}종목 (OHLCV 수집 성공)"
    )

    # US 데이터 조합
    us_data: dict[str, dict] = {}
    if us_universe:
        us_tickers = list(us_universe.keys())
        us_ohlcv   = await fetch_us_history(us_tickers, period="2y")
        for ticker, info in us_universe.items():
            df = us_ohlcv.get(ticker)
            if df is not None and not df.empty:
                us_data[ticker] = {**info, "df": df}

    elapsed = round(time.time() - t0, 1)
    logger.info(
        f"전체 수집 완료 — "
        f"KR {len(kr_data)}/{len(kr_universe)}, "
        f"US {len(us_data)}/{len(us_universe)}, "
        f"{elapsed}초"
    )

    return {
        "kr":                kr_data,
        "us":                us_data,
        "trading_day":       trading_day,
        "trading_date":      trading_date,
        "kr_universe_count": len(kr_universe),
        "us_universe_count": len(us_universe),
        "elapsed_sec":       elapsed,
    }
