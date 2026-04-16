"""
EIA API v2 기반 원유·천연가스 재고·생산량 데이터 수집
매주 수요일(원유재고), 목요일(천연가스 저장량) 발표
"""

import logging
import os
from typing import Any, Optional

import httpx

logger = logging.getLogger("agent.commodities.eia")

BASE_URL = "https://api.eia.gov/v2/"
DEFAULT_TIMEOUT = 30


def _get_api_key() -> Optional[str]:
    key = os.getenv("EIA_API_KEY")
    if not key:
        logger.warning("EIA_API_KEY 환경변수 미설정")
    return key


async def _fetch_eia(
    endpoint: str,
    params: dict[str, Any],
    timeout: int = DEFAULT_TIMEOUT,
) -> Optional[dict]:
    """EIA API v2 공통 요청"""

    api_key = _get_api_key()
    if not api_key:
        return None

    params["api_key"] = api_key
    url = f"{BASE_URL}{endpoint}"

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()

            if "response" in data and "data" in data["response"]:
                return data["response"]

            logger.warning(f"EIA 응답 구조 이상: {list(data.keys())}")
            return data
    except httpx.HTTPStatusError as e:
        logger.error(f"EIA HTTP 에러: {e.response.status_code} - {endpoint}")
        return None
    except Exception as e:
        logger.error(f"EIA 요청 실패: {e}")
        return None


async def fetch_crude_inventory(weeks: int = 52) -> Optional[list[dict]]:
    """주간 원유 기말재고 (Ending Stocks)
    매주 수요일 발표, 원유시장 핵심 지표
    """
    params = {
        "frequency": "weekly",
        "data[0]": "value",
        "facets[process][]": "SAE",      # Ending Stocks
        "facets[product][]": "EPC0",     # Crude Oil
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": str(weeks),
    }

    result = await _fetch_eia("petroleum/sum/sndw/data/", params)
    if result and "data" in result:
        return _parse_eia_data(result["data"])
    return None


async def fetch_crude_inventory_change(weeks: int = 12) -> Optional[list[dict]]:
    """주간 원유재고 변동량 (Weekly Change)"""
    params = {
        "frequency": "weekly",
        "data[0]": "value",
        "facets[process][]": "SWC",      # Weekly Change
        "facets[product][]": "EPC0",     # Crude Oil
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": str(weeks),
    }

    result = await _fetch_eia("petroleum/sum/sndw/data/", params)
    if result and "data" in result:
        return _parse_eia_data(result["data"])
    return None


async def fetch_gasoline_inventory(weeks: int = 12) -> Optional[list[dict]]:
    """주간 가솔린 재고"""
    params = {
        "frequency": "weekly",
        "data[0]": "value",
        "facets[process][]": "SAE",
        "facets[product][]": "EPM0F",    # Motor Gasoline
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": str(weeks),
    }

    result = await _fetch_eia("petroleum/sum/sndw/data/", params)
    if result and "data" in result:
        return _parse_eia_data(result["data"])
    return None


async def fetch_distillate_inventory(weeks: int = 12) -> Optional[list[dict]]:
    """주간 경유(디스틸레이트) 재고"""
    params = {
        "frequency": "weekly",
        "data[0]": "value",
        "facets[process][]": "SAE",
        "facets[product][]": "EPD0",     # Distillate Fuel Oil
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": str(weeks),
    }

    result = await _fetch_eia("petroleum/sum/sndw/data/", params)
    if result and "data" in result:
        return _parse_eia_data(result["data"])
    return None


async def fetch_spr(weeks: int = 12) -> Optional[list[dict]]:
    """전략비축유(SPR) 재고"""
    params = {
        "frequency": "weekly",
        "data[0]": "value",
        "facets[process][]": "SAE",
        "facets[product][]": "EPRRE",    # SPR
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": str(weeks),
    }

    result = await _fetch_eia("petroleum/sum/sndw/data/", params)
    if result and "data" in result:
        return _parse_eia_data(result["data"])
    return None


async def fetch_nat_gas_storage(weeks: int = 52) -> Optional[list[dict]]:
    """천연가스 주간 저장량 (매주 목요일 발표)"""
    params = {
        "frequency": "weekly",
        "data[0]": "value",
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": str(weeks),
    }

    result = await _fetch_eia("natural-gas/stor/wkly/data/", params)
    if result and "data" in result:
        return _parse_eia_data(result["data"])
    return None


async def fetch_spot_prices(days: int = 30) -> Optional[list[dict]]:
    """원유 현물가격 (WTI, Brent)"""
    params = {
        "frequency": "daily",
        "data[0]": "value",
        "sort[0][column]": "period",
        "sort[0][direction]": "desc",
        "length": str(days),
    }

    result = await _fetch_eia("petroleum/pri/spt/data/", params)
    if result and "data" in result:
        return _parse_eia_data(result["data"])
    return None


def _parse_eia_data(raw_data: list[dict]) -> list[dict]:
    """EIA 응답 데이터 정규화
    value 필드가 string으로 반환되므로 float 변환
    """
    parsed = []
    for row in raw_data:
        try:
            entry = {
                "period": row.get("period", ""),
                "product": row.get("product", ""),
                "process": row.get("process", ""),
                "value": float(row["value"]) if row.get("value") else None,
                "units": row.get("units", ""),
                "duoarea": row.get("duoarea", ""),
                "series": row.get("series", ""),
            }
            parsed.append(entry)
        except (ValueError, TypeError) as e:
            logger.warning(f"EIA 데이터 파싱 오류: {e}, row={row}")

    return parsed


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """EIA 전체 데이터 수집 오케스트레이터"""

    import asyncio

    logger.info(f"EIA 데이터 수집 시작: report_type={report_type}")

    weeks = 12 if report_type == "daily" else 52

    results = await asyncio.gather(
        fetch_crude_inventory(weeks),
        fetch_crude_inventory_change(min(weeks, 12)),
        fetch_gasoline_inventory(min(weeks, 12)),
        fetch_distillate_inventory(min(weeks, 12)),
        fetch_spr(min(weeks, 12)),
        fetch_nat_gas_storage(weeks),
        fetch_spot_prices(30 if report_type == "daily" else 90),
        return_exceptions=True,
    )

    keys = [
        "crude_inventory", "crude_change", "gasoline_inventory",
        "distillate_inventory", "spr", "nat_gas_storage", "spot_prices",
    ]

    data = {}
    for key, result in zip(keys, results):
        if isinstance(result, Exception):
            logger.error(f"EIA {key} 수집 예외: {result}")
            data[key] = None
        else:
            data[key] = result

    logger.info(f"EIA 수집 완료: {sum(1 for v in data.values() if v is not None)}/{len(keys)}개 성공")
    return data
