"""
비철금속(구리, 알루미늄) LME 데이터 수집
yfinance를 통한 선물 데이터 + 추가 LME 정보
"""

import asyncio
import logging
from typing import Any, Optional

import yfinance as yf

logger = logging.getLogger("agent.commodities.lme")

# LME 추적 대상
LME_TICKERS = {
    "COPPER":   "HG=F",    # COMEX Copper (LME 대리)
    "ALUMINUM": "ALI=F",   # COMEX Aluminum
}

# 구리 관련 ETF (LME 가격 proxy)
COPPER_ETFS = ["COPX", "CPER"]


async def fetch_lme_metals(
    period: str = "10d",
    interval: str = "1d",
) -> dict[str, Any]:
    """비철금속 가격 수집"""

    logger.info(f"LME 비철금속 수집 시작: period={period}")

    result: dict[str, Any] = {}

    try:
        data = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _download_metals(period, interval),
        )
        result.update(data)
    except Exception as e:
        logger.error(f"LME 수집 실패: {e}")

    return result


def _download_metals(period: str, interval: str) -> dict[str, Any]:
    """LME 금속 데이터 다운로드"""

    result = {}

    for name, ticker in LME_TICKERS.items():
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(period=period, interval=interval)

            if hist.empty:
                logger.warning(f"LME {name} ({ticker}): 데이터 없음")
                continue

            closes = hist["Close"].tolist()
            result[name] = {
                "ticker": ticker,
                "close": closes,
                "high": hist["High"].tolist(),
                "low": hist["Low"].tolist(),
                "volume": hist["Volume"].tolist(),
                "dates": [d.strftime("%Y-%m-%d") for d in hist.index],
                "latest": float(closes[-1]) if closes else None,
                "change_pct": _calc_change(closes),
            }
        except Exception as e:
            logger.warning(f"LME {name} 수집 실패: {e}")

    # 구리 채굴주 ETF 추가
    for etf_ticker in COPPER_ETFS:
        try:
            tk = yf.Ticker(etf_ticker)
            hist = tk.history(period=period, interval=interval)
            if not hist.empty:
                closes = hist["Close"].tolist()
                result[f"ETF_{etf_ticker}"] = {
                    "ticker": etf_ticker,
                    "close": closes,
                    "dates": [d.strftime("%Y-%m-%d") for d in hist.index],
                    "latest": float(closes[-1]) if closes else None,
                    "change_pct": _calc_change(closes),
                }
        except Exception:
            pass

    return result


def _calc_change(closes: list[float]) -> Optional[float]:
    """전일 대비 변동률 계산"""
    if len(closes) < 2:
        return None
    prev, curr = closes[-2], closes[-1]
    if prev == 0:
        return None
    return round((curr - prev) / prev * 100, 2)


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """LME 전체 데이터 수집"""

    period_map = {"daily": "10d", "weekly": "30d", "monthly": "90d"}
    period = period_map.get(report_type, "10d")

    return await fetch_lme_metals(period)
