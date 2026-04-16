"""
layer1_agents/industrials/collectors/order_collector.py

산업재 에이전트 — 수주·계약 데이터 수집기

수집 대상:
  1. FRED 산업재 거시지표 (ISM 제조업, 자본재 수주, 설비가동률)
  2. 조선 클락슨 수주잔량 (공개 페이지 파싱)
  3. 한국 방위사업청 공시 뉴스 파싱 (RSS)
  4. DART 수주 공시 키워드 검색
"""
from __future__ import annotations

import asyncio
import re
import traceback
from typing import Any

import httpx

from shared.utils import get_logger, today_str
from layer1_agents.industrials.config.industrials_config import FRED_SERIES

logger = get_logger("industrials.collectors.order")

# FRED API
FRED_BASE = "https://api.fred.stlouisfed.org/series/observations"

# 방위사업청 RSS
DAPA_RSS = "https://www.dapa.go.kr/dapa/bbs/selectBbsList.do?bbs_id=BBSMSTR_000000000045"

# 한국 조선해양플랜트협회 (KOSHIPA)
KOSHIPA_URL = "https://www.koshipa.or.kr"

# 클락슨 공개 시황 페이지 (로그인 없는 공개 섹션)
CLARKSON_MARKET_URL = "https://www.clarksons.net/n560/"


class IndustrialsOrderCollector:
    """수주·설비투자 지표 수집기"""

    def __init__(self, fred_api_key: str = "") -> None:
        self._fred_key = fred_api_key

    # ──────────────────────────────────────────
    # 퍼블릭 진입점
    # ──────────────────────────────────────────

    async def fetch_all(self, report_type: str = "daily") -> dict[str, Any]:
        """
        수주·거시지표 전체 수집

        반환 구조:
        {
          "fred_indicators":  {...},   # ISM, 자본재 수주, 설비가동률
          "defense_news":     [...],   # 방위사업청/방산 공시 뉴스
          "shipbuilding_orders": {...},# 조선 수주 현황
          "summary_text":     str,     # Claude 입력용 요약
          "meta":             {...}
        }
        """
        limit = {"daily": 3, "weekly": 12, "monthly": 24}.get(report_type, 3)

        tasks = [
            self._fetch_fred_indicators(limit),
            self._fetch_defense_procurement_news(),
            self._fetch_shipbuilding_summary(),
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        fred_data = results[0] if not isinstance(results[0], Exception) else {}
        def_news  = results[1] if not isinstance(results[1], Exception) else []
        ship_data = results[2] if not isinstance(results[2], Exception) else {}

        summary_text = self._build_summary(fred_data, def_news, ship_data)

        return {
            "fred_indicators":      fred_data,
            "defense_news":         def_news,
            "shipbuilding_orders":  ship_data,
            "summary_text":         summary_text,
            "meta": {
                "fetch_date":  today_str(),
                "report_type": report_type,
            },
        }

    # ──────────────────────────────────────────
    # FRED 지표 수집
    # ──────────────────────────────────────────

    async def _fetch_fred_indicators(
        self, limit: int
    ) -> dict[str, Any]:
        """ISM 제조업, 자본재 수주, 설비가동률 등 FRED 시리즈"""
        if not self._fred_key:
            logger.debug("FRED API 키 없음 — 스킵")
            return {}

        tasks = {
            name: self._fetch_fred_series(series_id, limit)
            for name, series_id in FRED_SERIES.items()
        }
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)

        out: dict[str, Any] = {}
        for name, result in zip(tasks.keys(), results):
            if isinstance(result, Exception):
                logger.debug(f"FRED {name} 실패: {result}")
                out[name] = []
            else:
                out[name] = result

        return out

    async def _fetch_fred_series(
        self, series_id: str, limit: int
    ) -> list[dict]:
        """단일 FRED 시리즈 수집"""
        params = {
            "series_id":     series_id,
            "api_key":       self._fred_key,
            "file_type":     "json",
            "sort_order":    "desc",
            "limit":         str(limit),
        }
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
                resp = await client.get(FRED_BASE, params=params)
                if resp.status_code != 200:
                    return []
                data = resp.json()

            observations = data.get("observations", [])
            return [
                {
                    "date":  obs.get("date", ""),
                    "value": obs.get("value", ""),
                }
                for obs in observations
                if obs.get("value") not in (".", None)
            ]
        except Exception:
            logger.debug(f"FRED {series_id} 오류\n{traceback.format_exc()}")
            return []

    # ──────────────────────────────────────────
    # 방위사업청 / 방산 공시 뉴스
    # ──────────────────────────────────────────

    async def _fetch_defense_procurement_news(self) -> list[dict]:
        """
        방산 관련 공시 뉴스 수집
        (방위사업청 RSS + 뉴스 키워드 파싱)
        """
        results: list[dict] = []

        # DART 공시 RSS (방산 키워드)
        dart_rss_urls = [
            "https://opendart.fss.or.kr/rss/recentDisclosure.xml",
        ]

        for url in dart_rss_urls:
            try:
                async with httpx.AsyncClient(
                    timeout=8,
                    headers={"User-Agent": "Mozilla/5.0"},
                    follow_redirects=True,
                ) as client:
                    resp = await client.get(url)
                    text = resp.text

                import feedparser
                parsed = feedparser.parse(text)

                # 방산·수주 키워드로 필터
                kws = ["방산", "수주", "방위", "군용", "무기", "탄약",
                       "조선", "함정", "잠수함", "발사체", "위성"]

                for entry in parsed.entries[:50]:
                    title = entry.get("title", "")
                    if any(kw in title for kw in kws):
                        results.append({
                            "title":     title,
                            "url":       entry.get("link", ""),
                            "source":    "DART",
                            "published": entry.get("published", ""),
                            "company":   entry.get("company", ""),
                        })

            except Exception as e:
                logger.debug(f"DART RSS 수집 실패: {e}")

        return results[:20]

    # ──────────────────────────────────────────
    # 조선 수주 현황
    # ──────────────────────────────────────────

    async def _fetch_shipbuilding_summary(self) -> dict[str, Any]:
        """
        조선업 수주 현황 수집
        - 수주 뉴스 파싱 (TradeWinds RSS 이미 news_collector에서 처리)
        - 여기서는 구조화된 수주 지표 반환
        """
        # 현재는 뉴스 기반 요약 반환
        # 향후 클락슨 API 키 확보 시 실제 수주잔량 연동 가능
        return {
            "note": "조선 수주 상세 데이터는 뉴스 다이제스트 참조",
            "data_source": "news_collector (TradeWinds, Lloyd's List)",
            "clarkson_url": CLARKSON_MARKET_URL,
            "key_metrics_to_track": [
                "글로벌 수주잔량 (CGT)",
                "한국 수주 점유율",
                "LNG선 신조 발주",
                "컨테이너선 발주",
                "군함 발주",
            ],
        }

    # ──────────────────────────────────────────
    # 요약 텍스트
    # ──────────────────────────────────────────

    def _build_summary(
        self,
        fred_data: dict,
        def_news: list[dict],
        ship_data: dict,
    ) -> str:
        """Claude 입력용 수주·지표 요약"""
        lines: list[str] = []
        lines.append("=== 산업재 수주·거시지표 요약 ===\n")

        # FRED 지표
        if fred_data:
            lines.append("[FRED 산업재 거시지표]")
            label_map = {
                "industrial_prod":    "산업생산지수(INDPRO)",
                "capacity_util":      "설비가동률(TCU)",
                "new_orders_cap_goods": "자본재신규수주",
                "durable_goods":      "내구재수주",
                "defense_spending":   "연방국방지출",
            }
            for key, label in label_map.items():
                obs = fred_data.get(key, [])
                if obs:
                    latest = obs[0]
                    prev   = obs[1] if len(obs) >= 2 else {}
                    val    = latest.get("value", "N/A")
                    date   = latest.get("date", "")
                    try:
                        chg = float(val) - float(prev.get("value", val))
                        chg_str = f"{chg:+.2f}"
                    except (ValueError, TypeError):
                        chg_str = "N/A"
                    lines.append(f"  {label}: {val} ({date}) 전기비 {chg_str}")
            lines.append("")

        # 방산 공시
        if def_news:
            lines.append(f"[방산·조선 수주 공시 TOP {min(10, len(def_news))}건]")
            for item in def_news[:10]:
                lines.append(
                    f"  • [{item.get('published','')[:10]}] "
                    f"{item['title']} ({item.get('company','')})"
                )
            lines.append("")

        return "\n".join(lines)
