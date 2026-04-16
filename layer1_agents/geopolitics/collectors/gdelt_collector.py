"""
layer1_agents/geopolitics/collectors/gdelt_collector.py
GDELT 2.0 Doc API — 지정학 이벤트·뉴스 수집 (API 키 불필요)

GDELT Doc API: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode, quote

import httpx

from layer1_agents.geopolitics.config.geo_config import (
    GDELT_DOC_API,
    GDELT_QUERY_TERMS,
    REGIONS,
)

logger = logging.getLogger("agent.geopolitics.gdelt")

# GDELT API 설정
GDELT_TIMESPAN  = "24h"          # 24시간 / 주간은 7d
GDELT_MAXRECORDS = 25            # 쿼리당 최대 기사 수
GDELT_MODE      = "ArtList"      # 기사 목록
GDELT_FORMAT    = "json"


class GDELTCollector:
    """GDELT 2.0 Doc API 기반 지정학 이벤트 수집기"""

    def __init__(self, report_type: str = "daily"):
        self.report_type = report_type
        self.timespan = "24h" if report_type == "daily" else "7d"
        self._client: httpx.AsyncClient | None = None

    # ──────────────────────────────────────────────
    # 공개 메서드
    # ──────────────────────────────────────────────

    async def fetch_all(self) -> dict[str, Any]:
        """전체 지정학 뉴스 수집"""
        logger.info(f"GDELT 수집 시작 — timespan={self.timespan}")
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            self._client = client

            tasks = [
                self._fetch_by_region(region_key, region_info)
                for region_key, region_info in REGIONS.items()
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        region_data: dict[str, Any] = {}
        total_articles = 0
        for (region_key, _), result in zip(REGIONS.items(), results):
            if isinstance(result, Exception):
                logger.warning(f"GDELT [{region_key}] 수집 실패: {result}")
                region_data[region_key] = {"articles": [], "error": str(result)}
            else:
                region_data[region_key] = result
                total_articles += len(result.get("articles", []))

        logger.info(f"GDELT 수집 완료 — 총 {total_articles}건")
        return {
            "regions": region_data,
            "total_articles": total_articles,
            "timespan": self.timespan,
            "collected_at": datetime.now().isoformat(),
        }

    # ──────────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────────

    async def _fetch_by_region(
        self, region_key: str, region_info: dict
    ) -> dict[str, Any]:
        """지역별 쿼리 실행"""
        keywords = region_info["keywords"]
        # 첫 2~3개 키워드로 OR 쿼리 조합
        query_parts = keywords[:3]
        query = " OR ".join(f'"{kw}"' for kw in query_parts[:2])

        params = {
            "query":      query,
            "mode":       GDELT_MODE,
            "maxrecords": GDELT_MAXRECORDS,
            "timespan":   self.timespan,
            "format":     GDELT_FORMAT,
            "sort":       "datedesc",
        }

        url = f"{GDELT_DOC_API}?{urlencode(params)}"
        logger.debug(f"GDELT [{region_key}] URL: {url}")

        try:
            resp = await self._client.get(url)
            resp.raise_for_status()
            # GDELT는 결과 없을 때 빈 body(200 OK)를 반환하므로 먼저 확인
            if not resp.content or not resp.text.strip():
                logger.debug(f"GDELT [{region_key}] 결과 없음 (빈 응답)")
                return {"articles": [], "error": None}
            data = resp.json()
        except httpx.HTTPStatusError as e:
            logger.warning(f"GDELT HTTP 오류 [{region_key}]: {e.response.status_code}")
            return {"articles": [], "error": f"HTTP {e.response.status_code}"}
        except ValueError as e:
            # JSON 파싱 실패 — 빈 응답 또는 HTML 에러 페이지
            logger.debug(f"GDELT [{region_key}] JSON 파싱 실패 (결과 없음으로 처리): {e}")
            return {"articles": [], "error": None}
        except Exception as e:
            logger.warning(f"GDELT 요청 실패 [{region_key}]: {e}")
            return {"articles": [], "error": str(e)}

        articles = []
        for art in data.get("articles", []):
            articles.append({
                "title":       art.get("title", ""),
                "url":         art.get("url", ""),
                "source":      art.get("domain", ""),
                "published":   art.get("seendate", ""),
                "language":    art.get("language", ""),
                "tone":        float(art.get("tone", 0.0)),
            })

        avg_tone = (
            sum(a["tone"] for a in articles) / len(articles)
            if articles else 0.0
        )

        return {
            "region":    region_key,
            "label":     region_info["label"],
            "query":     query,
            "articles":  articles,
            "count":     len(articles),
            "avg_tone":  round(avg_tone, 3),  # 음수 = 부정적, 양수 = 긍정적
        }

    async def fetch_global_event_count(self) -> dict[str, int]:
        """지역별 이벤트 건수 요약 (빠른 수집용)"""
        data = await self.fetch_all()
        counts = {}
        for region_key, region_data in data.get("regions", {}).items():
            counts[region_key] = region_data.get("count", 0)
        return counts
