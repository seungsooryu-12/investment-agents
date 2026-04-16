"""
yfinance 기반 선물 가격 + ETF OHLCV 데이터 수집
원자재 에이전트의 핵심 backbone 데이터 소스
"""

import asyncio
import logging
from typing import Any, Optional

import yfinance as yf
import pandas as pd

from ..config.commodity_master import (
    FUTURES_MASTER,
    ETF_TICKERS,
    FX_TICKERS,
    get_futures_tickers,
    get_krx_tickers_yf,
)

logger = logging.getLogger("agent.commodities.yfinance")

# 리포트 유형별 수집 기간
PERIOD_MAP = {
    "daily":   "35d",   # 1D/1W/1M 변동률 계산용 (약 25 거래일)
    "weekly":  "30d",
    "monthly": "90d",
}


async def fetch_futures(
    period: str = "10d",
    interval: str = "1d",
) -> dict[str, Any]:
    """선물 가격 데이터 수집 (async wrapper)"""

    tickers = get_futures_tickers()
    logger.info(f"선물 데이터 수집 시작: {len(tickers)}개 티커, period={period}")

    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _download_tickers(tickers, period, interval),
        )
        logger.info(f"선물 데이터 수집 완료: {len(result)}개 티커")
        return result
    except Exception as e:
        logger.error(f"선물 데이터 수집 실패: {e}")
        return {}


async def fetch_etfs(
    period: str = "10d",
    interval: str = "1d",
) -> dict[str, Any]:
    """ETF 가격 데이터 수집"""

    logger.info(f"ETF 데이터 수집 시작: {len(ETF_TICKERS)}개, period={period}")

    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _download_tickers(ETF_TICKERS, period, interval),
        )
        logger.info(f"ETF 데이터 수집 완료: {len(result)}개")
        return result
    except Exception as e:
        logger.error(f"ETF 데이터 수집 실패: {e}")
        return {}


async def fetch_fx(
    period: str = "10d",
    interval: str = "1d",
) -> dict[str, Any]:
    """FX 참조 데이터 (달러인덱스, 원달러)"""

    logger.info(f"FX 데이터 수집 시작: {FX_TICKERS}")

    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _download_tickers(FX_TICKERS, period, interval),
        )
        return result
    except Exception as e:
        logger.error(f"FX 데이터 수집 실패: {e}")
        return {}


async def fetch_krx_stocks(
    period: str = "10d",
    interval: str = "1d",
) -> dict[str, Any]:
    """KRX 관련주 가격 데이터"""

    tickers = get_krx_tickers_yf()
    logger.info(f"KRX 관련주 수집 시작: {len(tickers)}개")

    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _download_tickers(tickers, period, interval),
        )
        return result
    except Exception as e:
        logger.error(f"KRX 관련주 수집 실패: {e}")
        return {}


def _download_tickers(
    tickers: list[str],
    period: str,
    interval: str,
) -> dict[str, Any]:
    """yfinance 다운로드 후 dict 형태로 변환"""

    result: dict[str, Any] = {}

    for ticker in tickers:
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(period=period, interval=interval)

            if hist.empty:
                logger.warning(f"{ticker}: 데이터 없음")
                continue

            closes = hist["Close"].tolist()
            volumes = hist["Volume"].tolist()
            dates = [d.strftime("%Y-%m-%d") for d in hist.index]

            info = {}
            try:
                raw_info = tk.info
                info = {
                    "shortName": raw_info.get("shortName", ""),
                    "previousClose": raw_info.get("previousClose"),
                    "marketCap": raw_info.get("marketCap"),
                    "fiftyTwoWeekHigh": raw_info.get("fiftyTwoWeekHigh"),
                    "fiftyTwoWeekLow": raw_info.get("fiftyTwoWeekLow"),
                }
            except Exception:
                pass

            result[ticker] = {
                "close": closes,
                "high": hist["High"].tolist(),
                "low": hist["Low"].tolist(),
                "open": hist["Open"].tolist(),
                "volume": volumes,
                "dates": dates,
                "info": info,
            }
        except Exception as e:
            logger.warning(f"{ticker} 수집 실패: {e}")

    return result


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """모든 yfinance 데이터 병렬 수집"""

    period = PERIOD_MAP.get(report_type, "10d")
    logger.info(f"yfinance 전체 수집 시작: report_type={report_type}, period={period}")

    futures, etfs, fx, krx = await asyncio.gather(
        fetch_futures(period),
        fetch_etfs(period),
        fetch_fx(period),
        fetch_krx_stocks(period),
        return_exceptions=True,
    )

    # 예외 처리
    if isinstance(futures, Exception):
        logger.error(f"선물 수집 예외: {futures}")
        futures = {}
    if isinstance(etfs, Exception):
        logger.error(f"ETF 수집 예외: {etfs}")
        etfs = {}
    if isinstance(fx, Exception):
        logger.error(f"FX 수집 예외: {fx}")
        fx = {}
    if isinstance(krx, Exception):
        logger.error(f"KRX 수집 예외: {krx}")
        krx = {}

    return {
        "futures": futures,
        "etfs": etfs,
        "fx": fx,
        "krx": krx,
    }
