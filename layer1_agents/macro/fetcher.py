"""
layer1_agents/macro/fetcher.py

거시경제 데이터 수집 코디네이터.

이 파일은 이전 단일 fetcher 에서 리팩터링된 얇은 래퍼(coordinator)다.
실제 수집 로직은 collectors/ 하위 모듈에 위임하며,
agent.py 와 외부에서 fetch_all() 단일 진입점으로 호출한다.

하위 호환성 유지:
    - fetch_all() 시그니처 동일 유지
    - 반환 dict 키 구조 동일 유지 (interest_rates, inflation, ... , korea, market_etf)
"""

from __future__ import annotations

import asyncio
import traceback
from typing import Any

from shared.utils import get_logger, today_str

from layer1_agents.macro.collectors.fred_collector import FredCollector
from layer1_agents.macro.collectors.bok_ecos_collector import BokEcosCollector
from layer1_agents.macro.collectors.yfinance_collector import MacroYfinanceCollector
from layer1_agents.macro.collectors.news_collector import MacroNewsCollector
from layer1_agents.macro.config.macro_config import FRED_LIMIT_BY_TYPE

logger = get_logger("macro.fetcher")

# 싱글톤 인스턴스 (모듈 임포트 시 1회 생성)
_fred  = FredCollector()
_bok   = BokEcosCollector()
_yf    = MacroYfinanceCollector()
_news  = MacroNewsCollector()


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """
    매크로 에이전트에 필요한 모든 데이터를 병렬로 수집한다.

    Args:
        report_type: daily | weekly | monthly

    Returns:
        {
          "interest_rates": {...},
          "inflation":      {...},
          "gdp":            {...},
          "employment":     {...},
          "consumer":       {...},
          "pmi_trade":      {...},
          "market_data":    {bond_etf, global_etf, market_etf, fx, summary},
          "market_etf":     {...},   ← 하위 호환: market_data.market_etf 와 동일
          "korea":          {...},
          "events":         {upcoming_events, recent_news, fed_statements, surprises},
          "meta":           {report_type, fetch_date},
        }
    """
    limit = FRED_LIMIT_BY_TYPE.get(report_type, 6)
    logger.info(
        f"[macro] 전체 데이터 수집 시작 — type={report_type}, fred_limit={limit}"
    )

    # ── 병렬 수집 ──────────────────────────────
    results = await asyncio.gather(
        _fred.fetch_all_groups(limit=limit),
        _bok.fetch_all(),
        _yf.fetch_all(report_type=report_type),
        _news.fetch_all(),
        return_exceptions=True,
    )

    def _safe(val: Any, name: str) -> Any:
        if isinstance(val, Exception):
            logger.error(f"[macro.{name}] 수집 실패: {val}")
            return {}
        return val

    fred_groups:  dict = _safe(results[0], "fred")
    korea_data:   dict = _safe(results[1], "bok_ecos")
    market_data:  dict = _safe(results[2], "yfinance")
    events_data:  dict = _safe(results[3], "news")

    raw: dict[str, Any] = {
        # FRED 6개 그룹 (하위 호환 키 유지)
        "interest_rates": fred_groups.get("interest_rates", {}),
        "inflation":      fred_groups.get("inflation", {}),
        "gdp":            fred_groups.get("gdp", {}),
        "employment":     fred_groups.get("employment", {}),
        "consumer":       fred_groups.get("consumer", {}),
        "pmi_trade":      fred_groups.get("pmi_trade", {}),

        # yfinance 시장 데이터 (신규 구조)
        "market_data": market_data,

        # 하위 호환: 기존 코드가 market_etf 키를 직접 참조하는 부분
        "market_etf": market_data.get("market_etf", {}),

        # 한국 거시 (BOK ECOS + 파생)
        "korea": korea_data,

        # 경제 이벤트·뉴스
        "events": events_data,

        # 메타
        "meta": {
            "report_type": report_type,
            "fetch_date":  today_str(),
        },
    }

    # ── 수집 현황 로그 ─────────────────────────
    def _cnt(d: dict) -> int:
        return sum(1 for v in d.values() if v)

    logger.info(
        f"[macro] 수집 완료 — "
        f"rates={_cnt(raw['interest_rates'])}, "
        f"inflation={_cnt(raw['inflation'])}, "
        f"gdp={_cnt(raw['gdp'])}, "
        f"employment={_cnt(raw['employment'])}, "
        f"consumer={_cnt(raw['consumer'])}, "
        f"pmi={_cnt(raw['pmi_trade'])}, "
        f"market_groups={len(market_data)}, "
        f"korea_series={_cnt({k: v for k, v in korea_data.items() if isinstance(v, list)})}, "
        f"events_upcoming={len(events_data.get('upcoming_events', []))}"
    )
    return raw
