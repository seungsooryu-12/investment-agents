"""
layer1_agents/geopolitics/fetcher.py
지정학 에이전트 데이터 수집 오케스트레이터
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from layer1_agents.geopolitics.collectors.gdelt_collector import GDELTCollector
from layer1_agents.geopolitics.collectors.news_collector import NewsCollector
from layer1_agents.geopolitics.collectors.risk_asset_collector import RiskAssetCollector
from shared.utils import today_str

logger = logging.getLogger("agent.geopolitics.fetcher")


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """지정학 전체 데이터 병렬 수집"""
    logger.info(f"=== 지정학 데이터 수집 시작: report_type={report_type} ===")
    start = datetime.now()

    gdelt_collector = GDELTCollector(report_type=report_type)
    news_collector  = NewsCollector(report_type=report_type)
    asset_collector = RiskAssetCollector(report_type=report_type)

    # 세 소스 병렬 수집
    gdelt_task  = gdelt_collector.fetch_all()
    news_task   = news_collector.fetch_all()
    asset_task  = asset_collector.fetch_all()

    gdelt_result, news_result, asset_result = await asyncio.gather(
        gdelt_task, news_task, asset_task,
        return_exceptions=True,
    )

    # 오류 처리
    if isinstance(gdelt_result, Exception):
        logger.warning(f"GDELT 수집 실패: {gdelt_result}")
        gdelt_result = {"regions": {}, "total_articles": 0, "error": str(gdelt_result)}

    if isinstance(news_result, Exception):
        logger.warning(f"RSS 뉴스 수집 실패: {news_result}")
        news_result = {"articles": [], "by_region": {}, "error": str(news_result)}

    if isinstance(asset_result, Exception):
        logger.warning(f"자산 수집 실패: {asset_result}")
        asset_result = {"assets": {}, "risk_signals": [], "category_summary": {}}

    # 분석용 텍스트 생성
    news_digest     = _build_news_digest(news_result, gdelt_result, report_type)
    market_snapshot = _build_market_snapshot(asset_result)
    gdelt_summary   = _build_gdelt_summary(gdelt_result)

    elapsed = (datetime.now() - start).total_seconds()
    logger.info(f"=== 지정학 데이터 수집 완료: {elapsed:.1f}초 ===")

    return {
        "gdelt":          gdelt_result,
        "news":           news_result,
        "assets":         asset_result,
        # 분석용 텍스트 (Claude 프롬프트에 직접 삽입)
        "news_digest":     news_digest,
        "market_snapshot": market_snapshot,
        "gdelt_summary":   gdelt_summary,
        "meta": {
            "report_type":  report_type,
            "collected_at": datetime.now().isoformat(),
            "elapsed_sec":  elapsed,
            "date":         today_str(),
        },
    }


# ──────────────────────────────────────────────
# 텍스트 빌더 (Claude 프롬프트용)
# ──────────────────────────────────────────────

def _build_news_digest(
    news_data: dict, gdelt_data: dict, report_type: str
) -> str:
    """뉴스 다이제스트 텍스트 조립"""
    from layer1_agents.geopolitics.collectors.news_collector import NewsCollector
    from layer1_agents.geopolitics.config.geo_config import REGIONS

    collector = NewsCollector(report_type=report_type)
    max_per_region = 5 if report_type in ("weekly", "monthly") else 3
    return collector.build_digest(news_data, max_per_region=max_per_region)


def _build_market_snapshot(asset_data: dict) -> str:
    """자산 스냅샷 텍스트 조립"""
    from layer1_agents.geopolitics.collectors.risk_asset_collector import RiskAssetCollector

    collector = RiskAssetCollector()
    return collector.build_market_snapshot_text(asset_data)


def _build_gdelt_summary(gdelt_data: dict) -> str:
    """GDELT 이벤트 요약 텍스트 조립"""
    from layer1_agents.geopolitics.config.geo_config import REGIONS

    lines = ["=== GDELT 지정학 이벤트 분석 ===\n"]
    total = gdelt_data.get("total_articles", 0)
    timespan = gdelt_data.get("timespan", "")
    lines.append(f"수집 기간: {timespan} / 총 {total}건\n")

    region_labels = {k: v["label"] for k, v in REGIONS.items()}

    for region_key, region_data in gdelt_data.get("regions", {}).items():
        if isinstance(region_data, dict) and "error" not in region_data:
            label = region_labels.get(region_key, region_key)
            count = region_data.get("count", 0)
            tone  = region_data.get("avg_tone", 0)
            tone_str = (
                "긍정적" if tone > 1 else ("부정적" if tone < -1 else "중립")
            )
            lines.append(f"[{label}] {count}건 | 어조: {tone_str} ({tone:+.2f})")

            for art in region_data.get("articles", [])[:3]:
                title = art.get("title", "")[:80]
                src   = art.get("source", "")
                lines.append(f"  • [{src}] {title}")

    return "\n".join(lines)
