"""
전략광물(텅스텐, 리튬, 희토류) 데이터 수집
선물시장이 없는 광물은 크롤링 + ETF 간접추적으로 보완

Fallback 전략:
1순위: 현물가 크롤링 (SMM, Asian Metal)
2순위: ETF 가격으로 간접 추정 (LIT, REMX)
3순위: 직전 수집 데이터 유지 + "데이터 미갱신" 플래그
"""

import asyncio
import logging
from typing import Any, Optional

import httpx
import yfinance as yf

logger = logging.getLogger("agent.commodities.strategic")

# 전략광물 ETF
STRATEGIC_ETFS = {
    "LIT":  "Global X Lithium & Battery Tech",
    "REMX": "VanEck Rare Earth/Strategic Metals",
    "BATT": "Amplify Lithium & Battery Tech",
    "PICK": "iShares MSCI Global Metals & Mining",
}

# 크롤링 소스 URL (접속 가능 여부는 런타임에 확인)
CRAWL_SOURCES = {
    "lithium": {
        "smm": "https://www.smm.cn/",
        "mining_com": "https://www.mining.com/markets/",
    },
    "tungsten": {
        "asian_metal": "https://www.asianmetal.com/",
    },
    "rare_earth": {
        "smm": "https://www.smm.cn/",
        "mining_com": "https://www.mining.com/markets/",
    },
}

DEFAULT_TIMEOUT = 30


async def fetch_lithium() -> dict[str, Any]:
    """리튬(탄산리튬, 수산화리튬) 가격 수집

    1순위: 크롤링 (SMM)
    2순위: LIT ETF 간접 추적
    """

    result: dict[str, Any] = {
        "source": "none",
        "li_carbonate": None,
        "li_hydroxide": None,
        "etf_proxy": None,
    }

    # 1순위: 크롤링 시도
    try:
        crawled = await _crawl_lithium_prices()
        if crawled:
            result.update(crawled)
            result["source"] = "crawl"
            logger.info("리튬 가격 크롤링 성공")
            return result
    except Exception as e:
        logger.warning(f"리튬 크롤링 실패, ETF fallback: {e}")

    # 2순위: ETF 간접 추적
    try:
        etf_data = await asyncio.get_event_loop().run_in_executor(
            None, lambda: _get_etf_proxy("LIT"),
        )
        if etf_data:
            result["etf_proxy"] = etf_data
            result["source"] = "etf_proxy"
    except Exception as e:
        logger.warning(f"LIT ETF fallback 실패: {e}")

    return result


async def fetch_tungsten() -> dict[str, Any]:
    """텅스텐(APT) 가격 수집

    1순위: Asian Metal 크롤링
    2순위: USGS 데이터 (연간, 지연)
    """

    result: dict[str, Any] = {
        "source": "none",
        "apt_price": None,
        "apt_unit": "$/mtu",
    }

    # 1순위: 크롤링
    try:
        crawled = await _crawl_tungsten_prices()
        if crawled:
            result.update(crawled)
            result["source"] = "crawl"
            logger.info("텅스텐 가격 크롤링 성공")
            return result
    except Exception as e:
        logger.warning(f"텅스텐 크롤링 실패: {e}")

    # 텅스텐은 ETF 직접 proxy가 없으므로 PICK으로 간접 참조
    try:
        etf_data = await asyncio.get_event_loop().run_in_executor(
            None, lambda: _get_etf_proxy("PICK"),
        )
        if etf_data:
            result["etf_proxy"] = etf_data
            result["source"] = "etf_proxy"
    except Exception:
        pass

    return result


async def fetch_rare_earth() -> dict[str, Any]:
    """희토류(NdPr, Dy) 가격 수집

    1순위: 크롤링
    2순위: REMX ETF 간접 추적
    """

    result: dict[str, Any] = {
        "source": "none",
        "ndpr_price": None,
        "dy_price": None,
        "etf_proxy": None,
    }

    # 1순위: 크롤링
    try:
        crawled = await _crawl_rare_earth_prices()
        if crawled:
            result.update(crawled)
            result["source"] = "crawl"
            logger.info("희토류 가격 크롤링 성공")
            return result
    except Exception as e:
        logger.warning(f"희토류 크롤링 실패, ETF fallback: {e}")

    # 2순위: REMX ETF
    try:
        etf_data = await asyncio.get_event_loop().run_in_executor(
            None, lambda: _get_etf_proxy("REMX"),
        )
        if etf_data:
            result["etf_proxy"] = etf_data
            result["source"] = "etf_proxy"
    except Exception:
        pass

    return result


async def fetch_strategic_etfs(period: str = "10d") -> dict[str, Any]:
    """전략광물 관련 ETF 일괄 수집"""

    logger.info(f"전략광물 ETF 수집 시작: {list(STRATEGIC_ETFS.keys())}")

    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: _download_etfs(period),
        )
        return result
    except Exception as e:
        logger.error(f"전략광물 ETF 수집 실패: {e}")
        return {}


def _download_etfs(period: str) -> dict[str, Any]:
    """ETF 데이터 다운로드"""
    result = {}

    for ticker, name in STRATEGIC_ETFS.items():
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(period=period, interval="1d")

            if hist.empty:
                continue

            closes = hist["Close"].tolist()
            result[ticker] = {
                "name": name,
                "close": closes,
                "dates": [d.strftime("%Y-%m-%d") for d in hist.index],
                "latest": float(closes[-1]) if closes else None,
                "change_pct": _calc_change(closes),
            }
        except Exception as e:
            logger.warning(f"ETF {ticker} 수집 실패: {e}")

    return result


def _get_etf_proxy(ticker: str) -> Optional[dict[str, Any]]:
    """단일 ETF proxy 데이터"""
    try:
        tk = yf.Ticker(ticker)
        hist = tk.history(period="5d", interval="1d")
        if hist.empty:
            return None

        closes = hist["Close"].tolist()
        return {
            "ticker": ticker,
            "latest": float(closes[-1]) if closes else None,
            "change_pct": _calc_change(closes),
            "dates": [d.strftime("%Y-%m-%d") for d in hist.index],
        }
    except Exception:
        return None


def _calc_change(closes: list[float]) -> Optional[float]:
    if len(closes) < 2:
        return None
    prev, curr = closes[-2], closes[-1]
    if prev == 0:
        return None
    return round((curr - prev) / prev * 100, 2)


# ──────────────────────────────────────────
# 크롤링 함수 (실패 허용, fallback 보장)
# ──────────────────────────────────────────

async def _crawl_lithium_prices() -> Optional[dict[str, Any]]:
    """리튬 현물가 크롤링 (SMM, mining.com)
    크롤링 대상 사이트의 구조 변경 시 수정 필요
    """
    # 크롤링 구현 — 사이트 구조에 따라 업데이트 필요
    # 현재는 placeholder, 실제 배포 시 BeautifulSoup 파서 구현
    logger.info("리튬 크롤링 시도 (placeholder)")
    return None


async def _crawl_tungsten_prices() -> Optional[dict[str, Any]]:
    """텅스텐 APT 가격 크롤링 (Asian Metal)"""
    logger.info("텅스텐 크롤링 시도 (placeholder)")
    return None


async def _crawl_rare_earth_prices() -> Optional[dict[str, Any]]:
    """희토류 현물가 크롤링 (NdPr, Dy)"""
    logger.info("희토류 크롤링 시도 (placeholder)")
    return None


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """전략광물 전체 데이터 수집"""

    logger.info(f"전략광물 수집 시작: report_type={report_type}")
    period_map = {"daily": "10d", "weekly": "30d", "monthly": "90d"}
    period = period_map.get(report_type, "10d")

    lithium, tungsten, rare_earth, etfs = await asyncio.gather(
        fetch_lithium(),
        fetch_tungsten(),
        fetch_rare_earth(),
        fetch_strategic_etfs(period),
        return_exceptions=True,
    )

    result = {}
    for key, val in [
        ("lithium", lithium),
        ("tungsten", tungsten),
        ("rare_earth", rare_earth),
        ("etfs", etfs),
    ]:
        if isinstance(val, Exception):
            logger.error(f"전략광물 {key} 수집 예외: {val}")
            result[key] = {"source": "error", "error": str(val)}
        else:
            result[key] = val

    return result
