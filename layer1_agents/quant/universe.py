"""
layer1_agents/quant/universe.py
국내(KR) + 미국(US) 스크리닝 유니버스 빌더.

KR: 한국투자증권 API (FHPST01710000 시총 상위) → 시가총액 1조원 이상
US: S&P500 (Wikipedia) + Russell 1000 (iShares IWB) → 시가총액 $1B 이상
"""

from __future__ import annotations

import json
import traceback
from datetime import date
from pathlib import Path
from typing import Optional

from shared.utils import get_logger

logger = get_logger("quant.universe")

_CACHE_DIR    = Path(__file__).parent.parent.parent / ".cache"
_CACHE_DIR.mkdir(exist_ok=True)
_IWB_CACHE    = _CACHE_DIR / "iwb_holdings.json"
_IWB_CACHE_DAYS = 30


# ─────────────────────────────────────────────────
# 미국 유니버스 (US)
# ─────────────────────────────────────────────────

def get_us_universe() -> dict[str, dict]:
    """
    S&P500 + Russell 1000 종목 반환.
    {ticker: {name, market_cap, market}} 형태.
    시총 $1B 이상은 S&P500은 사실상 전부 충족하므로 리스트 그대로 반환.
    Russell 1000 추가분만 캐시로 관리.
    """
    tickers: dict[str, dict] = {}

    sp500 = _get_sp500_tickers()
    tickers.update(sp500)

    iwb_extra = _get_iwb_extra_tickers(sp500)
    for t, info in iwb_extra.items():
        if t not in tickers:
            tickers[t] = info

    logger.info(f"US 유니버스 -- {len(tickers)}종목 (S&P500 + Russell 1000)")
    return tickers


def _get_sp500_tickers() -> dict[str, dict]:
    try:
        import pandas as pd
        url    = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
        tables = pd.read_html(url, attrs={"id": "constituents"})
        df     = tables[0]
        result: dict[str, dict] = {}
        for _, row in df.iterrows():
            ticker = str(row.get("Symbol", "")).strip().replace(".", "-")
            name   = str(row.get("Security", ticker))
            if ticker:
                result[ticker] = {"name": name, "market_cap": None, "market": "US"}
        logger.info(f"S&P500 Wikipedia 파싱 -- {len(result)}종목")
        return result
    except Exception:
        logger.warning(f"S&P500 파싱 실패\n{traceback.format_exc()}")
        return {}


def _get_iwb_extra_tickers(sp500: dict[str, dict]) -> dict[str, dict]:
    """iShares IWB 보유 종목에서 S&P500 이외 종목 (30일 캐시)."""
    if _IWB_CACHE.exists():
        try:
            cache = json.loads(_IWB_CACHE.read_text(encoding="utf-8"))
            cache_date = date.fromisoformat(cache.get("date", "2000-01-01"))
            if (date.today() - cache_date).days < _IWB_CACHE_DAYS:
                extra = {t: v for t, v in cache["tickers"].items() if t not in sp500}
                logger.info(f"IWB 캐시 사용 -- {len(extra)}종목 추가")
                return extra
        except Exception:
            pass

    try:
        import pandas as pd
        import requests
        url  = (
            "https://www.ishares.com/us/products/239707/IWB/1467271812596.ajax"
            "?fileType=csv&fileName=IWB_holdings&dataType=fund"
        )
        resp = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code != 200:
            raise ValueError(f"HTTP {resp.status_code}")

        from io import StringIO
        lines = resp.text.splitlines()
        header_idx = next((i for i, l in enumerate(lines) if "Ticker" in l), None)
        if header_idx is None:
            raise ValueError("Ticker 컬럼 없음")

        df = pd.read_csv(StringIO("\n".join(lines[header_idx:])))
        all_tickers: dict[str, dict] = {}
        for _, row in df.iterrows():
            t = str(row.get("Ticker", "")).strip()
            n = str(row.get("Name", t)).strip()
            if t and t != "nan" and t.replace("-", "").isalpha():
                all_tickers[t.replace(".", "-")] = {"name": n, "market_cap": None, "market": "US"}

        _IWB_CACHE.write_text(
            json.dumps({"date": date.today().isoformat(), "tickers": all_tickers}, ensure_ascii=False),
            encoding="utf-8",
        )
        extra = {t: v for t, v in all_tickers.items() if t not in sp500}
        logger.info(f"IWB holdings 다운로드 -- {len(extra)}종목 추가")
        return extra
    except Exception:
        logger.warning(f"IWB holdings 다운로드 실패\n{traceback.format_exc()}")
        return {}
