"""
layer1_agents/fx/fetcher.py
FX 에이전트 데이터 수집 오케스트레이터
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from layer1_agents.fx.collectors.yfinance_collector import FXYfinanceCollector
from layer1_agents.fx.collectors.cross_validator import CrossValidator
from layer1_agents.fx.collectors.chart_generator import ChartGenerator
from shared.utils import today_str

logger = logging.getLogger("agent.fx.fetcher")


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """FX 전체 데이터 병렬 수집"""
    logger.info(f"=== FX 데이터 수집 시작: report_type={report_type} ===")
    start = datetime.now()

    collector  = FXYfinanceCollector(report_type=report_type)
    validator  = CrossValidator()
    chart_gen  = ChartGenerator()

    # 1. yfinance 메인 수집
    yf_data = await collector.fetch_all()

    # 2. 교차검증 + 차트 병렬 실행
    currencies = yf_data.get("snapshot", {}).get("currencies", [])

    validation_task = validator.validate_async(currencies)
    chart_task      = chart_gen.generate_all_async()

    validation_result, chart_paths = await asyncio.gather(
        validation_task, chart_task, return_exceptions=True
    )

    if isinstance(validation_result, Exception):
        logger.warning(f"교차검증 실패: {validation_result}")
        validation_result = {"total_flags": 0, "report_text": "", "results": []}

    if isinstance(chart_paths, Exception):
        logger.warning(f"차트 생성 실패: {chart_paths}")
        chart_paths = []

    elapsed = (datetime.now() - start).total_seconds()
    logger.info(f"=== FX 데이터 수집 완료: {elapsed:.1f}초 ===")

    return {
        "yfinance":   yf_data,
        "validation": validation_result,
        "chart_paths": [str(p) for p in chart_paths],
        "meta": {
            "report_type": report_type,
            "collected_at": datetime.now().isoformat(),
            "elapsed_sec": elapsed,
        },
    }
