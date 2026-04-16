"""
데이터 수집 통합 오케스트레이터
6개 collector 모듈을 병렬 호출하여 raw_data dict를 조립
"""

import asyncio
import logging
from typing import Any

from .collectors import (
    yfinance_collector,
    eia_collector,
    usda_collector,
    lme_collector,
    strategic_minerals_collector,
    news_collector,
)

logger = logging.getLogger("agent.commodities.fetcher")


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """전체 데이터 수집 오케스트레이터

    6개 collector를 병렬 실행하고 결과를 통합 dict로 반환한다.

    Args:
        report_type: "daily" | "weekly" | "monthly"

    Returns:
        {
            "yfinance": {...},      # 선물/ETF/FX/KRX 가격
            "eia": {...},           # 원유/가스 재고
            "usda": {...},          # 곡물 수급 (WASDE)
            "lme": {...},           # 비철금속
            "strategic_minerals": {...},  # 전략광물
            "news": {...},          # 뉴스 헤드라인
            "meta": {...},          # 수집 메타데이터
        }
    """

    logger.info(f"=== 데이터 수집 시작: report_type={report_type} ===")

    # 6개 collector 병렬 실행
    results = await asyncio.gather(
        yfinance_collector.fetch_all(report_type),
        eia_collector.fetch_all(report_type),
        usda_collector.fetch_all(report_type),
        lme_collector.fetch_all(report_type),
        strategic_minerals_collector.fetch_all(report_type),
        news_collector.fetch_all(report_type),
        return_exceptions=True,
    )

    keys = ["yfinance", "eia", "usda", "lme", "strategic_minerals", "news"]

    raw_data: dict[str, Any] = {}

    for key, result in zip(keys, results):
        if isinstance(result, Exception):
            logger.error(f"[{key}] 수집 예외 발생: {result}")
            raw_data[key] = {"error": str(result)}
        else:
            raw_data[key] = result
            logger.info(f"[{key}] 수집 완료")

    # 메타데이터 추가
    from shared.utils import now_iso
    raw_data["meta"] = {
        "report_type": report_type,
        "collected_at": now_iso(),
        "collectors": {
            key: "error" if isinstance(result, Exception) else "ok"
            for key, result in zip(keys, results)
        },
    }

    success_count = sum(1 for r in results if not isinstance(r, Exception))
    logger.info(f"=== 데이터 수집 완료: {success_count}/{len(keys)}개 성공 ===")

    return raw_data
