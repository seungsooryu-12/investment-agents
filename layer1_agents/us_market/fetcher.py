"""
layer1_agents/us_market/fetcher.py
미국 주식시장 에이전트 데이터 수집 오케스트레이터.

yfinance + FRED 두 수집기를 병렬 실행 후 결과를 통합한다.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from layer1_agents.us_market.collectors.yfinance_collector import USMarketYfinanceCollector
from layer1_agents.us_market.collectors.fred_collector import USMarketFredCollector
from shared.utils import today_str

logger = logging.getLogger("agent.us_market.fetcher")


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """
    미국 주식시장 전체 데이터 병렬 수집.

    Returns:
        {
          "yfinance": {...},   # USMarketYfinanceCollector 결과
          "fred":     {...},   # USMarketFredCollector 결과
          "meta":     {...},   # 수집 메타정보
        }
    """
    logger.info(f"=== 미국 주식시장 데이터 수집 시작: report_type={report_type} ===")
    start = datetime.now()

    yf_collector   = USMarketYfinanceCollector(report_type=report_type)
    fred_collector = USMarketFredCollector()

    # yfinance와 FRED 병렬 수집
    yf_result, fred_result = await asyncio.gather(
        yf_collector.fetch_all(),
        fred_collector.fetch_all(limit=8),
        return_exceptions=True,
    )

    if isinstance(yf_result, Exception):
        logger.error(f"yfinance 수집 실패: {yf_result}")
        yf_result = {"snapshot": {}, "analysis_text": "", "alerts": [], "vix_level": 0.0, "vix_regime": "unknown"}

    if isinstance(fred_result, Exception):
        logger.error(f"FRED 수집 실패: {fred_result}")
        fred_result = {"raw": {}, "latest": {}, "signals": [], "analysis_text": ""}

    elapsed = (datetime.now() - start).total_seconds()
    logger.info(f"=== 미국 주식시장 데이터 수집 완료: {elapsed:.1f}초 ===")

    # 통합 분석 텍스트 (yfinance + FRED)
    combined_text = "\n\n".join(filter(None, [
        yf_result.get("analysis_text", ""),
        fred_result.get("analysis_text", ""),
    ]))

    # 전체 알림 병합 (yfinance 알림 + FRED 신호)
    all_alerts = (
        yf_result.get("alerts", []) +
        fred_result.get("signals", [])
    )

    return {
        "yfinance":       yf_result,
        "fred":           fred_result,
        "analysis_text":  combined_text,
        "all_alerts":     all_alerts,
        "vix_level":      yf_result.get("vix_level", 0.0),
        "vix_regime":     yf_result.get("vix_regime", "unknown"),
        "market_breadth_score": yf_result.get("market_breadth_score", 0.0),
        "meta": {
            "report_type":  report_type,
            "collected_at": datetime.now().isoformat(),
            "elapsed_sec":  elapsed,
            "date":         today_str(),
        },
    }
