"""
layer1_agents/macro/collectors/news_collector.py

경제 이벤트·뉴스 수집 모듈.

수집 대상:
    1. FRED 최근 릴리즈 캘린더 — 핵심 지표 발표 예정/실제 날짜
    2. RSS 뉴스 피드 — Fed, ECB, BOK 공식 보도자료, 주요 경제 뉴스
    3. Finnhub 경제 캘린더 — 예상치/실제치 서프라이즈 데이터 (.env: FINNHUB_API_KEY)

설계 원칙:
    - 각 소스 실패는 개별 try/except 로 격리 → 나머지 소스는 계속 수집
    - 결과는 단순 list[dict] 로 반환 → Claude 프롬프트에 직접 주입
"""

from __future__ import annotations

import asyncio
import traceback
from datetime import datetime, timedelta
from typing import Any

from shared.utils import get_env, get_logger

logger = get_logger("macro.collectors.news")

# RSS 피드 URL
RSS_FEEDS: dict[str, str] = {
    "fed_press":    "https://www.federalreserve.gov/feeds/press_all.xml",
    "fed_speeches": "https://www.federalreserve.gov/feeds/speeches.xml",
    "bok_news":     "https://www.bok.or.kr/portal/bbs/B0000246/list.do?menuNo=200690&pageIndex=1&searchCnd=&searchWrd=&startDt=&endDt=",
    "ft_economy":   "https://www.ft.com/rss/home/uk",
    "wsj_economy":  "https://feeds.a.dj.com/rss/RSSMarketsMain.xml",
}

# Finnhub 경제 캘린더 API
FINNHUB_CALENDAR_URL = "https://finnhub.io/api/v1/calendar/economic"

# 핵심 이벤트 키워드 (필터링용)
KEY_EVENT_KEYWORDS: list[str] = [
    "FOMC", "Federal Reserve", "interest rate", "CPI", "PCE", "inflation",
    "nonfarm", "unemployment", "GDP", "PMI", "ISM", "retail sales",
    "한국은행", "기준금리", "물가", "고용", "금리",
]


class MacroNewsCollector:
    """경제 이벤트·뉴스 수집 클래스"""

    def __init__(self) -> None:
        self._finnhub_key: str = get_env("FINNHUB_API_KEY", "")

    # ──────────────────────────────────────────
    # 메인 수집
    # ──────────────────────────────────────────

    async def fetch_all(self, days_ahead: int = 7) -> dict[str, Any]:
        """
        경제 이벤트·뉴스 전체 수집.

        Args:
            days_ahead: 향후 N일 이벤트 캘린더 수집 범위

        Returns:
            {
              "upcoming_events":  list[dict],   # 향후 경제 이벤트
              "recent_news":      list[dict],   # 최근 주요 뉴스
              "fed_statements":   list[dict],   # 연준 공식 발표
              "surprises":        list[dict],   # 컨센서스 대비 서프라이즈
              "fetch_errors":     list[str],    # 수집 실패 소스 목록
            }
        """
        logger.info("경제 이벤트/뉴스 수집 시작")

        results = await asyncio.gather(
            self._fetch_finnhub_calendar(days_ahead=days_ahead),
            self._fetch_rss_news(),
            return_exceptions=True,
        )

        calendar_data = results[0] if not isinstance(results[0], Exception) else {}
        rss_data      = results[1] if not isinstance(results[1], Exception) else {}

        errors: list[str] = []
        if isinstance(results[0], Exception):
            errors.append(f"finnhub_calendar: {results[0]}")
        if isinstance(results[1], Exception):
            errors.append(f"rss_news: {results[1]}")

        output: dict[str, Any] = {
            "upcoming_events": calendar_data.get("upcoming", []),
            "recent_news":     rss_data.get("articles", []),
            "fed_statements":  rss_data.get("fed", []),
            "surprises":       calendar_data.get("surprises", []),
            "fetch_errors":    errors,
        }

        total_items = sum(
            len(v) for k, v in output.items()
            if k != "fetch_errors" and isinstance(v, list)
        )
        logger.info(f"경제 이벤트/뉴스 수집 완료 — 총 {total_items}건, 오류={len(errors)}건")
        return output

    # ──────────────────────────────────────────
    # Finnhub 경제 캘린더
    # ──────────────────────────────────────────

    async def _fetch_finnhub_calendar(self, days_ahead: int = 7) -> dict[str, Any]:
        """
        Finnhub 경제 캘린더 API 수집.
        FINNHUB_API_KEY 없으면 빈 결과 반환.
        """
        if not self._finnhub_key:
            logger.debug("FINNHUB_API_KEY 없음 — 캘린더 수집 스킵")
            return {"upcoming": [], "surprises": []}

        try:
            from shared.data_fetcher import fetch_json

            today = datetime.today()
            from_dt = today.strftime("%Y-%m-%d")
            to_dt   = (today + timedelta(days=days_ahead)).strftime("%Y-%m-%d")

            url = (
                f"{FINNHUB_CALENDAR_URL}"
                f"?from={from_dt}&to={to_dt}&token={self._finnhub_key}"
            )
            data = await fetch_json(url)
            events: list[dict] = data.get("economicCalendar", []) if data else []

            # 향후 이벤트 / 최근 서프라이즈 분리
            upcoming  = [e for e in events if e.get("actual") is None]
            surprises = [
                e for e in events
                if e.get("actual") is not None
                and e.get("estimate") is not None
                and e.get("actual") != e.get("estimate")
            ]

            logger.info(
                f"Finnhub 캘린더 수집 완료 — "
                f"upcoming={len(upcoming)}, surprises={len(surprises)}"
            )
            return {"upcoming": upcoming[:20], "surprises": surprises[:10]}

        except Exception:
            logger.warning(f"Finnhub 캘린더 수집 실패\n{traceback.format_exc()}")
            return {"upcoming": [], "surprises": []}

    # ──────────────────────────────────────────
    # RSS 뉴스 수집
    # ──────────────────────────────────────────

    async def _fetch_rss_news(self) -> dict[str, Any]:
        """
        Fed/주요 경제 RSS 피드 수집.
        feedparser 없으면 간단한 XML 파싱으로 폴백.
        """
        articles: list[dict] = []
        fed_statements: list[dict] = []

        try:
            import feedparser  # type: ignore

            loop = asyncio.get_event_loop()

            async def _parse_one(name: str, url: str) -> list[dict]:
                try:
                    feed = await loop.run_in_executor(None, feedparser.parse, url)
                    items = []
                    for entry in feed.entries[:5]:
                        title   = getattr(entry, "title", "")
                        summary = getattr(entry, "summary", "")[:300]
                        link    = getattr(entry, "link", "")
                        pub     = getattr(entry, "published", "")
                        items.append({
                            "source":  name,
                            "title":   title,
                            "summary": summary,
                            "link":    link,
                            "published": pub,
                        })
                    return items
                except Exception as e:
                    logger.debug(f"RSS [{name}] 파싱 실패: {e}")
                    return []

            tasks = [_parse_one(name, url) for name, url in RSS_FEEDS.items()]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for name, result in zip(RSS_FEEDS.keys(), results):
                if isinstance(result, Exception) or not result:
                    continue
                if "fed" in name:
                    fed_statements.extend(result)
                else:
                    articles.extend(result)

            # 키워드 필터링
            articles = self._filter_by_keywords(articles)

        except ImportError:
            logger.debug("feedparser 미설치 — RSS 수집 스킵")

        return {"articles": articles[:15], "fed": fed_statements[:10]}

    # ──────────────────────────────────────────
    # 유틸
    # ──────────────────────────────────────────

    @staticmethod
    def _filter_by_keywords(articles: list[dict]) -> list[dict]:
        """핵심 경제 키워드가 포함된 기사만 필터링."""
        filtered = []
        for art in articles:
            text = (art.get("title", "") + " " + art.get("summary", "")).lower()
            if any(kw.lower() in text for kw in KEY_EVENT_KEYWORDS):
                filtered.append(art)
        return filtered
