"""
shared/data_fetcher.py
공통 데이터 수집 유틸리티.

각 에이전트의 fetcher.py 는 이 모듈의 함수들을 적극 활용한다.
"""

from __future__ import annotations

import asyncio
import traceback
from typing import Any, Optional

import httpx
from dotenv import load_dotenv

from shared.utils import get_env, get_logger, require_env

load_dotenv()

logger = get_logger("data_fetcher")

# 기본 요청 타임아웃 (초)
DEFAULT_TIMEOUT = 30
# 재시도 횟수
DEFAULT_RETRIES = 3


# ──────────────────────────────────────────────
# 저수준 HTTP 클라이언트
# ──────────────────────────────────────────────

async def fetch_json(
    url: str,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
) -> Optional[dict]:
    """
    GET 요청으로 JSON 응답을 받아온다.
    실패 시 retries 만큼 재시도 후 None 반환.
    """
    for attempt in range(1, retries + 1):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(url, params=params, headers=headers)
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPStatusError as e:
            logger.warning(
                f"HTTP {e.response.status_code} — {url} (시도 {attempt}/{retries})"
            )
        except httpx.RequestError as e:
            logger.warning(f"요청 오류 — {url}: {e} (시도 {attempt}/{retries})")
        except Exception:
            logger.error(f"예상치 못한 오류 — {url}\n{traceback.format_exc()}")
            return None

        if attempt < retries:
            await asyncio.sleep(2 ** attempt)  # 지수 백오프

    logger.error(f"fetch_json 실패 — {retries}회 모두 실패: {url}")
    return None


async def fetch_text(
    url: str,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> Optional[str]:
    """GET 요청으로 텍스트 응답을 받아온다."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            return resp.text
    except Exception:
        logger.error(f"fetch_text 실패 — {url}\n{traceback.format_exc()}")
        return None


# ──────────────────────────────────────────────
# FRED (Federal Reserve Economic Data)
# ──────────────────────────────────────────────

async def fetch_fred(
    series_id: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    limit: int = 10,
) -> Optional[list[dict]]:
    """
    FRED API 에서 경제 데이터를 조회한다.
    반환: [{"date": "2026-04-01", "value": "1.23"}, ...]
    """
    api_key = get_env("FRED_API_KEY")
    if not api_key:
        logger.warning("FRED_API_KEY 미설정 — FRED 데이터 건너뜀")
        return None

    params: dict[str, Any] = {
        "series_id":     series_id,
        "api_key":       api_key,
        "file_type":     "json",
        "sort_order":    "desc",
        "limit":         limit,
    }
    if start:
        params["observation_start"] = start
    if end:
        params["observation_end"] = end

    data = await fetch_json(
        "https://api.stlouisfed.org/fred/series/observations",
        params=params,
    )
    if data and "observations" in data:
        return data["observations"]
    return None


# ──────────────────────────────────────────────
# yfinance (Yahoo Finance) — 비동기 래퍼
# ──────────────────────────────────────────────

async def fetch_yfinance(
    tickers: list[str],
    period: str = "5d",
    interval: str = "1d",
) -> dict[str, Any]:
    """
    yfinance 에서 주가 데이터를 비동기로 조회한다.
    반환: {ticker: {"close": [...], "volume": [...], "info": {...}}}
    """
    try:
        import yfinance as yf

        result: dict[str, Any] = {}

        def _fetch_sync() -> None:
            for ticker in tickers:
                try:
                    t = yf.Ticker(ticker)
                    hist = t.history(period=period, interval=interval)
                    info = t.info or {}
                    result[ticker] = {
                        "close":   hist["Close"].tolist() if not hist.empty else [],
                        "volume":  hist["Volume"].tolist() if not hist.empty else [],
                        "dates":   [str(d.date()) for d in hist.index],
                        "info":    {
                            "name":            info.get("longName", ticker),
                            "market_cap":      info.get("marketCap"),
                            "pe_ratio":        info.get("trailingPE"),
                            "52w_high":        info.get("fiftyTwoWeekHigh"),
                            "52w_low":         info.get("fiftyTwoWeekLow"),
                            "current_price":   info.get("currentPrice") or info.get("regularMarketPrice"),
                        },
                    }
                except Exception as e:
                    logger.warning(f"yfinance 조회 실패 — {ticker}: {e}")
                    result[ticker] = {}

        # yfinance는 동기 라이브러리이므로 별도 스레드에서 실행
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _fetch_sync)
        return result

    except ImportError:
        logger.error("yfinance 미설치 — 'pip install yfinance' 필요")
        return {}


# ──────────────────────────────────────────────
# Alpha Vantage
# ──────────────────────────────────────────────

async def fetch_alpha_vantage(
    function: str,
    symbol: str,
    extra_params: Optional[dict] = None,
) -> Optional[dict]:
    """
    Alpha Vantage API 조회.
    function 예시: "GLOBAL_QUOTE", "TIME_SERIES_DAILY", "FX_DAILY"
    """
    api_key = get_env("ALPHA_VANTAGE_API_KEY")
    if not api_key:
        logger.warning("ALPHA_VANTAGE_API_KEY 미설정 — 건너뜀")
        return None

    params: dict[str, Any] = {
        "function": function,
        "symbol":   symbol,
        "apikey":   api_key,
    }
    if extra_params:
        params.update(extra_params)

    return await fetch_json("https://www.alphavantage.co/query", params=params)


# ──────────────────────────────────────────────
# 한국은행 ECOS
# ──────────────────────────────────────────────

async def fetch_bok_ecos(
    stat_code: str,
    item_code: str = "?",
    start_date: str = "20260101",
    end_date: str = "20261231",
    period_type: str = "D",  # D/M/Q/A
) -> Optional[list[dict]]:
    """
    한국은행 ECOS API 에서 경제 통계를 조회한다.
    """
    api_key = get_env("BOK_ECOS_API_KEY")
    if not api_key:
        logger.warning("BOK_ECOS_API_KEY 미설정 — 건너뜀")
        return None

    url = (
        f"https://ecos.bok.or.kr/api/StatisticSearch/"
        f"{api_key}/json/kr/1/100/{stat_code}/{period_type}/"
        f"{start_date}/{end_date}/{item_code}"
    )
    data = await fetch_json(url)
    if data and "StatisticSearch" in data:
        return data["StatisticSearch"].get("row", [])
    return None


# ──────────────────────────────────────────────
# HTML 파싱 유틸 (네이버금융 등)
# ──────────────────────────────────────────────

async def parse_html_table(
    url: str,
    table_index: int = 0,
    headers: Optional[dict] = None,
) -> Optional[list[dict]]:
    """
    URL 에서 HTML을 받아 테이블을 파싱한다.
    pandas.read_html 을 내부에서 사용한다.
    """
    try:
        import pandas as pd

        html = await fetch_text(url, headers=headers)
        if not html:
            return None

        tables = pd.read_html(html, encoding="utf-8")
        if not tables or table_index >= len(tables):
            return None

        df = tables[table_index]
        return df.to_dict(orient="records")
    except ImportError:
        logger.error("pandas 미설치 — 'pip install pandas lxml' 필요")
        return None
    except Exception:
        logger.error(f"parse_html_table 실패 — {url}\n{traceback.format_exc()}")
        return None
