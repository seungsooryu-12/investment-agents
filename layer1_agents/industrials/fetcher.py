"""
layer1_agents/industrials/fetcher.py

산업재 에이전트 데이터 수집 코디네이터

이 파일은 agent.py와 외부에서 fetch_all() 단일 진입점으로 호출한다.
실제 수집 로직은 collectors/ 하위 모듈에 위임한다.

반환 구조:
{
  "market":  yfinance (테마별 종목 + 벤치마크 + 매크로),
  "news":    RSS 뉴스 (테마별 분류 + 다이제스트),
  "orders":  FRED + 방산·조선 수주 공시,
  "meta":    {report_type, fetch_date}
}
"""
from __future__ import annotations

import asyncio
import os
import traceback
from typing import Any

from shared.utils import get_logger, today_str

from layer1_agents.industrials.collectors.yfinance_collector import IndustrialsYfinanceCollector
from layer1_agents.industrials.collectors.news_collector import IndustrialsNewsCollector
from layer1_agents.industrials.collectors.order_collector import IndustrialsOrderCollector

logger = get_logger("industrials.fetcher")

# ── 싱글톤 인스턴스 ──────────────────────────────
_yf    = IndustrialsYfinanceCollector()
_news  = IndustrialsNewsCollector()


def _get_order_collector() -> IndustrialsOrderCollector:
    """FRED API 키는 런타임에 환경변수에서 로드"""
    fred_key = os.getenv("FRED_API_KEY", "")
    return IndustrialsOrderCollector(fred_api_key=fred_key)


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """
    산업재 에이전트 전체 데이터 병렬 수집.

    Args:
        report_type: daily | weekly | monthly

    Returns:
        {
          "market":  {...},   # yfinance: 테마별 종목 + 벤치마크 + 매크로
          "news":    {...},   # RSS 뉴스: 테마 분류 + digest
          "orders":  {...},   # FRED + 수주 공시
          "meta":    {...}
        }
    """
    logger.info(f"[industrials] 전체 데이터 수집 시작 — type={report_type}")

    _order = _get_order_collector()

    # ── 3개 수집기 병렬 실행 ────────────────────
    results = await asyncio.gather(
        _yf.fetch_all(report_type=report_type),
        _news.fetch_all(report_type=report_type),
        _order.fetch_all(report_type=report_type),
        return_exceptions=True,
    )

    def _safe(val: Any, name: str, fallback: Any = {}) -> Any:
        if isinstance(val, Exception):
            logger.error(f"[industrials.{name}] 수집 실패: {val}\n{traceback.format_exc()}")
            return fallback
        return val

    market_data = _safe(results[0], "yfinance", {})
    news_data   = _safe(results[1], "news",     {"all_articles": [], "by_theme": {}, "digest": "", "counts": {}})
    order_data  = _safe(results[2], "orders",   {"fred_indicators": {}, "defense_news": [], "summary_text": ""})

    raw: dict[str, Any] = {
        "market": market_data,
        "news":   news_data,
        "orders": order_data,
        "meta": {
            "report_type": report_type,
            "fetch_date":  today_str(),
        },
    }

    # ── 수집 현황 로그 ──────────────────────────
    try:
        theme_counts = {
            tid: len(tv.get("tickers", {}))
            for tid, tv in market_data.get("themes", {}).items()
        }
        total_tickers = sum(theme_counts.values())
        news_total    = news_data.get("counts", {}).get("total", 0)
        def_news      = len(order_data.get("defense_news", []))

        logger.info(
            f"[industrials] 수집 완료 — "
            f"종목={total_tickers}개 "
            f"(방산:{theme_counts.get('defense',0)}, "
            f"조선:{theme_counts.get('shipbuilding',0)}, "
            f"우주:{theme_counts.get('aerospace',0)}, "
            f"기계:{theme_counts.get('machinery',0)}, "
            f"철강:{theme_counts.get('steel',0)}, "
            f"원전:{theme_counts.get('nuclear_energy',0)}), "
            f"뉴스={news_total}건, "
            f"방산공시={def_news}건"
        )
    except Exception:
        logger.debug("수집 통계 로그 실패 (무시)")

    return raw
