"""
layer1_agents/industrials/collectors/news_collector.py

산업재 에이전트 — RSS 뉴스 수집기

수집 소스:
  - 국제 방산 전문지 (Defense News, Breaking Defense, Janes)
  - 조선·해운 (TradeWinds, Lloyd's List)
  - 우주·항공 (SpaceNews, Aviation Week)
  - 원전·에너지 (World Nuclear News)
  - 국내 경제지 (한경, 매경, 연합뉴스)
"""
from __future__ import annotations

import asyncio
import traceback
from datetime import datetime, timezone
from typing import Any

import httpx
import feedparser

from shared.utils import get_logger, today_str
from layer1_agents.industrials.config.industrials_config import (
    NEWS_FEEDS,
    NEWS_RELEVANCE_KEYWORDS,
    THEMES,
)

logger = get_logger("industrials.collectors.news")


class IndustrialsNewsCollector:
    """산업재 RSS 뉴스 수집 + 관련성 필터링 + 테마 분류"""

    REQUEST_TIMEOUT = 8    # 초
    MAX_PER_FEED    = 10   # 피드당 최대 기사 수
    MAX_ARTICLES    = 60   # 전체 최대

    def __init__(self) -> None:
        self._theme_keywords: dict[str, list[str]] = {
            tid: td["keywords"]
            for tid, td in THEMES.items()
        }

    # ──────────────────────────────────────────
    # 퍼블릭 진입점
    # ──────────────────────────────────────────

    async def fetch_all(self, report_type: str = "daily") -> dict[str, Any]:
        """
        뉴스 수집 → 관련성 필터 → 테마 분류

        반환 구조:
        {
          "all_articles":     [{"title", "url", "source", "published", "summary", "themes"}, ...],
          "by_theme": {
            "defense":        [...],
            "shipbuilding":   [...],
            ...
          },
          "digest":           str,   # Claude 입력용 요약 텍스트
          "counts": {"total": N, "by_theme": {...}},
          "meta": {...}
        }
        """
        logger.info(f"뉴스 수집 시작 — 피드 수: {len(NEWS_FEEDS)}")

        # ── 피드 병렬 수집 ──────────────────────
        tasks = [self._fetch_feed(feed) for feed in NEWS_FEEDS]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_articles: list[dict] = []
        for r in results:
            if isinstance(r, list):
                all_articles.extend(r)
            elif isinstance(r, Exception):
                logger.debug(f"피드 수집 예외: {r}")

        # ── 관련성 필터 ─────────────────────────
        filtered = self._filter_relevant(all_articles)

        # ── 중복 제거 (제목 기준) ────────────────
        seen_titles: set[str] = set()
        unique: list[dict] = []
        for art in filtered:
            key = art["title"].lower()[:80]
            if key not in seen_titles:
                seen_titles.add(key)
                unique.append(art)

        # ── 정렬 (최신순) + 개수 제한 ────────────
        unique.sort(key=lambda x: x.get("published", ""), reverse=True)
        unique = unique[: self.MAX_ARTICLES]

        # ── 테마 분류 ───────────────────────────
        by_theme = self._classify_by_theme(unique)

        # ── Claude 입력용 요약 ───────────────────
        digest = self._build_digest(unique, by_theme, report_type)

        # ── 통계 ────────────────────────────────
        counts = {
            "total": len(unique),
            "by_theme": {tid: len(arts) for tid, arts in by_theme.items()},
        }

        logger.info(
            f"뉴스 수집 완료 — 필터 후 {len(unique)}건 "
            f"(방산:{counts['by_theme'].get('defense',0)}, "
            f"조선:{counts['by_theme'].get('shipbuilding',0)}, "
            f"우주:{counts['by_theme'].get('aerospace',0)})"
        )

        return {
            "all_articles": unique,
            "by_theme":     by_theme,
            "digest":       digest,
            "counts":       counts,
            "meta": {
                "fetch_date":  today_str(),
                "report_type": report_type,
                "feeds_tried": len(NEWS_FEEDS),
            },
        }

    # ──────────────────────────────────────────
    # 피드 수집
    # ──────────────────────────────────────────

    async def _fetch_feed(self, feed: dict[str, str]) -> list[dict]:
        """단일 RSS 피드 수집 및 파싱"""
        url  = feed["url"]
        name = feed["name"]
        try:
            async with httpx.AsyncClient(
                timeout=self.REQUEST_TIMEOUT,
                headers={"User-Agent": "Mozilla/5.0 InvestmentBot/1.0"},
                follow_redirects=True,
            ) as client:
                resp = await client.get(url)
                text = resp.text

            parsed  = feedparser.parse(text)
            entries = parsed.entries[: self.MAX_PER_FEED]
            articles = []

            for entry in entries:
                title   = entry.get("title", "").strip()
                link    = entry.get("link", "")
                summary = entry.get("summary", entry.get("description", ""))[:300]
                pub_raw = entry.get("published", entry.get("updated", ""))

                pub_str = self._parse_date(pub_raw)

                if not title:
                    continue

                articles.append({
                    "title":     title,
                    "url":       link,
                    "source":    name,
                    "published": pub_str,
                    "summary":   summary,
                    "themes":    [],
                })

            logger.debug(f"피드 파싱 완료: {name} → {len(articles)}건")
            return articles

        except httpx.TimeoutException:
            logger.debug(f"피드 타임아웃: {name}")
            return []
        except Exception:
            logger.debug(f"피드 수집 오류: {name}\n{traceback.format_exc()}")
            return []

    # ──────────────────────────────────────────
    # 필터 및 분류
    # ──────────────────────────────────────────

    def _filter_relevant(self, articles: list[dict]) -> list[dict]:
        """산업재 관련성 키워드로 필터링"""
        result = []
        kws = [k.lower() for k in NEWS_RELEVANCE_KEYWORDS]

        for art in articles:
            text = (art.get("title", "") + " " + art.get("summary", "")).lower()
            if any(kw in text for kw in kws):
                result.append(art)
        return result

    def _classify_by_theme(
        self, articles: list[dict]
    ) -> dict[str, list[dict]]:
        """기사를 테마별로 분류 (복수 테마 허용)"""
        by_theme: dict[str, list[dict]] = {tid: [] for tid in THEMES}

        for art in articles:
            text = (art["title"] + " " + art.get("summary", "")).lower()
            matched: list[str] = []

            for tid, kws in self._theme_keywords.items():
                if any(kw.lower() in text for kw in kws):
                    matched.append(tid)

            art["themes"] = matched
            for tid in matched:
                by_theme[tid].append(art)

        return by_theme

    # ──────────────────────────────────────────
    # Claude 입력용 다이제스트
    # ──────────────────────────────────────────

    def _build_digest(
        self,
        articles: list[dict],
        by_theme: dict[str, list[dict]],
        report_type: str,
    ) -> str:
        """뉴스 요약 텍스트 (Claude 프롬프트 입력용)"""
        lines: list[str] = []
        lines.append(f"=== 산업재 뉴스 다이제스트 ({today_str()}) ===\n")

        # 테마별 주요 헤드라인
        theme_labels = {tid: td["label"] for tid, td in THEMES.items()}
        for tid, arts in by_theme.items():
            if not arts:
                continue
            label = theme_labels.get(tid, tid)
            lines.append(f"[{label}]")
            for art in arts[:5]:
                pub = art.get("published", "")[:10]
                lines.append(f"  • [{pub}] {art['title']} ({art['source']})")
                if art.get("summary"):
                    lines.append(f"    {art['summary'][:150]}")
            lines.append("")

        # 전체 최신 기사 (테마 미분류 포함)
        lines.append("[전체 최신 기사 TOP 20]")
        for art in articles[:20]:
            themes_str = ",".join(art.get("themes", [])) or "기타"
            lines.append(
                f"  • [{art.get('published','')[:10]}] [{themes_str}] "
                f"{art['title']} ({art['source']})"
            )

        return "\n".join(lines)

    # ──────────────────────────────────────────
    # 유틸
    # ──────────────────────────────────────────

    @staticmethod
    def _parse_date(raw: str) -> str:
        """RSS 날짜 문자열 → ISO 8601 str (실패 시 원본 반환)"""
        if not raw:
            return ""
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(raw)
            return dt.strftime("%Y-%m-%dT%H:%M:%S")
        except Exception:
            pass
        try:
            for fmt in (
                "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%d %H:%M:%S",
                "%a, %d %b %Y %H:%M:%S %z",
            ):
                try:
                    dt = datetime.strptime(raw[:30].strip(), fmt)
                    return dt.strftime("%Y-%m-%dT%H:%M:%S")
                except ValueError:
                    continue
        except Exception:
            pass
        return raw[:19]
