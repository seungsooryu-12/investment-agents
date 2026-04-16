"""
layer1_agents/geopolitics/collectors/news_collector.py
RSS 피드 기반 지정학 뉴스 수집기
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
import feedparser

from layer1_agents.geopolitics.config.geo_config import (
    NEWS_FEEDS,
    GEO_KEYWORDS,
    REGIONS,
)

logger = logging.getLogger("agent.geopolitics.news")

MAX_ITEMS_PER_FEED    = 20   # 피드당 최대 기사 수
MAX_ITEMS_TOTAL       = 60   # 전체 최대 기사 수
KEYWORD_MATCH_MINIMUM = 1    # 관련성 판별 최소 키워드 매치 수


class NewsCollector:
    """RSS 피드 기반 지정학 뉴스 수집기"""

    def __init__(self, report_type: str = "daily"):
        self.report_type = report_type

    # ──────────────────────────────────────────────
    # 공개 메서드
    # ──────────────────────────────────────────────

    async def fetch_all(self) -> dict[str, Any]:
        """전체 RSS 피드에서 지정학 뉴스 수집"""
        logger.info(f"RSS 뉴스 수집 시작 — 피드 {len(NEWS_FEEDS)}개")

        async with httpx.AsyncClient(
            timeout=20.0,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 InvestmentAgent/1.0"},
        ) as client:
            tasks = [self._fetch_feed(client, feed) for feed in NEWS_FEEDS]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        all_articles: list[dict] = []
        feed_stats: list[dict] = []

        for feed_cfg, result in zip(NEWS_FEEDS, results):
            if isinstance(result, Exception):
                logger.warning(f"RSS [{feed_cfg['name']}] 실패: {result}")
                feed_stats.append({
                    "name": feed_cfg["name"],
                    "count": 0,
                    "error": str(result),
                })
                continue
            articles = result.get("articles", [])
            all_articles.extend(articles)
            feed_stats.append({
                "name":  feed_cfg["name"],
                "count": len(articles),
            })

        # 지정학 관련 필터링
        geo_articles = self._filter_geopolitical(all_articles)

        # 시간순 정렬 (최신 우선)
        geo_articles.sort(key=lambda a: a.get("published_ts", 0), reverse=True)

        # 지역별 분류
        by_region = self._classify_by_region(geo_articles)

        # 상위 N건만 유지
        geo_articles = geo_articles[:MAX_ITEMS_TOTAL]

        logger.info(
            f"RSS 수집 완료 — 전체 {len(all_articles)}건 → 지정학 {len(geo_articles)}건"
        )

        return {
            "articles":        geo_articles,
            "by_region":       by_region,
            "total_collected": len(all_articles),
            "geo_filtered":    len(geo_articles),
            "feed_stats":      feed_stats,
            "collected_at":    datetime.now().isoformat(),
        }

    # ──────────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────────

    async def _fetch_feed(
        self, client: httpx.AsyncClient, feed_cfg: dict
    ) -> dict[str, Any]:
        """단일 RSS 피드 수집"""
        name = feed_cfg["name"]
        url  = feed_cfg["url"]
        try:
            resp = await client.get(url)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.text)
        except Exception as e:
            logger.debug(f"RSS [{name}] 수집 실패: {e}")
            raise

        articles = []
        for entry in parsed.entries[:MAX_ITEMS_PER_FEED]:
            title   = entry.get("title",   "").strip()
            summary = entry.get("summary", "").strip()
            link    = entry.get("link",    "")

            # 발행 시각 파싱
            pub_ts = 0.0
            pub_str = ""
            try:
                if hasattr(entry, "published"):
                    dt = parsedate_to_datetime(entry.published)
                    pub_ts  = dt.timestamp()
                    pub_str = dt.isoformat()
            except Exception:
                pass

            articles.append({
                "title":        title,
                "summary":      summary[:300],
                "url":          link,
                "source":       name,
                "published":    pub_str,
                "published_ts": pub_ts,
            })

        return {"feed": name, "articles": articles}

    def _filter_geopolitical(self, articles: list[dict]) -> list[dict]:
        """지정학 관련 기사만 필터링"""
        geo_articles = []
        keywords_lower = [kw.lower() for kw in GEO_KEYWORDS]

        for article in articles:
            text = (
                (article.get("title", "") + " " + article.get("summary", ""))
                .lower()
            )
            matched = [kw for kw in keywords_lower if kw in text]
            if len(matched) >= KEYWORD_MATCH_MINIMUM:
                article["matched_keywords"] = matched[:5]
                article["relevance_score"]  = len(matched)
                geo_articles.append(article)

        # 관련성 점수 높은 순 정렬
        geo_articles.sort(key=lambda a: a["relevance_score"], reverse=True)
        return geo_articles

    def _classify_by_region(self, articles: list[dict]) -> dict[str, list[dict]]:
        """기사를 지역별로 분류"""
        by_region: dict[str, list[dict]] = {key: [] for key in REGIONS}
        by_region["other"] = []

        for article in articles:
            text = (
                article.get("title", "") + " " + article.get("summary", "")
            ).lower()

            matched_region = "other"
            max_matches = 0
            for region_key, region_info in REGIONS.items():
                count = sum(
                    1 for kw in region_info["keywords"] if kw.lower() in text
                )
                if count > max_matches:
                    max_matches = count
                    matched_region = region_key

            article["region"] = matched_region
            by_region[matched_region].append(article)

        return by_region

    def build_digest(self, data: dict, max_per_region: int = 3) -> str:
        """분석 프롬프트용 뉴스 다이제스트 텍스트 생성"""
        lines = [f"=== 지정학 뉴스 다이제스트 ({data.get('collected_at','')[:10]}) ===\n"]
        by_region = data.get("by_region", {})

        region_labels = {k: v["label"] for k, v in REGIONS.items()}
        region_labels["other"] = "기타"

        for region_key, articles in by_region.items():
            if not articles:
                continue
            label = region_labels.get(region_key, region_key)
            lines.append(f"\n[{label}] ({len(articles)}건)")
            for art in articles[:max_per_region]:
                title = art.get("title", "")[:100]
                src   = art.get("source", "")
                pub   = art.get("published", "")[:10]
                lines.append(f"  • [{src}] {title} ({pub})")

        total = data.get("geo_filtered", 0)
        lines.append(f"\n총 {total}건의 지정학 관련 뉴스 수집")
        return "\n".join(lines)
