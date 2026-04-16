"""
원자재 관련 뉴스 헤드라인 수집
RSS + yfinance 뉴스 API 활용
"""

import asyncio
import logging
import re
from typing import Any, Optional
from datetime import datetime, timedelta

import httpx
import yfinance as yf

from ..config.commodity_master import NEWS_TICKERS, RSS_FEEDS
from ..config.thresholds import NEWS_KEYWORD_PATTERNS

logger = logging.getLogger("agent.commodities.news")

DEFAULT_TIMEOUT = 20
MAX_NEWS_PER_TICKER = 10
MAX_RSS_ITEMS = 20


async def fetch_yfinance_news() -> list[dict[str, Any]]:
    """yfinance 티커별 뉴스 수집"""

    logger.info(f"yfinance 뉴스 수집: {NEWS_TICKERS}")

    try:
        news_items = await asyncio.get_event_loop().run_in_executor(
            None, _collect_yf_news,
        )
        logger.info(f"yfinance 뉴스 {len(news_items)}건 수집")
        return news_items
    except Exception as e:
        logger.error(f"yfinance 뉴스 수집 실패: {e}")
        return []


def _collect_yf_news() -> list[dict[str, Any]]:
    """yfinance 뉴스 동기 수집"""
    all_news = []
    seen_titles = set()

    for ticker in NEWS_TICKERS:
        try:
            tk = yf.Ticker(ticker)
            news = tk.news or []

            for item in news[:MAX_NEWS_PER_TICKER]:
                title = item.get("title", "")
                if title in seen_titles:
                    continue
                seen_titles.add(title)

                all_news.append({
                    "title": title,
                    "publisher": item.get("publisher", ""),
                    "link": item.get("link", ""),
                    "published": item.get("providerPublishTime", ""),
                    "ticker": ticker,
                    "source": "yfinance",
                })
        except Exception as e:
            logger.warning(f"{ticker} 뉴스 수집 실패: {e}")

    return all_news


async def fetch_rss_news() -> list[dict[str, Any]]:
    """RSS 피드 뉴스 수집"""

    logger.info(f"RSS 뉴스 수집: {list(RSS_FEEDS.keys())}")

    tasks = [
        _fetch_single_rss(name, url)
        for name, url in RSS_FEEDS.items()
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_news = []
    for result in results:
        if isinstance(result, Exception):
            logger.warning(f"RSS 수집 예외: {result}")
        elif result:
            all_news.extend(result)

    logger.info(f"RSS 뉴스 {len(all_news)}건 수집")
    return all_news


async def _fetch_single_rss(name: str, url: str) -> list[dict[str, Any]]:
    """단일 RSS 피드 수집 및 파싱"""

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            resp = await client.get(url)
            resp.raise_for_status()

            # feedparser로 파싱 시도
            try:
                import feedparser
                feed = feedparser.parse(resp.text)

                items = []
                for entry in feed.entries[:MAX_RSS_ITEMS]:
                    items.append({
                        "title": entry.get("title", ""),
                        "link": entry.get("link", ""),
                        "published": entry.get("published", ""),
                        "summary": entry.get("summary", "")[:200],
                        "source": f"rss_{name}",
                    })
                return items

            except ImportError:
                logger.warning("feedparser 미설치, RSS 기본 파싱 시도")
                return _basic_rss_parse(resp.text, name)

    except Exception as e:
        logger.warning(f"RSS {name} 수집 실패: {e}")
        return []


def _basic_rss_parse(xml_text: str, source_name: str) -> list[dict[str, Any]]:
    """feedparser 없을 때 기본 RSS 파싱 (정규식 기반)"""
    items = []

    title_pattern = re.compile(r"<title>(.*?)</title>", re.DOTALL)
    link_pattern = re.compile(r"<link>(.*?)</link>", re.DOTALL)

    titles = title_pattern.findall(xml_text)
    links = link_pattern.findall(xml_text)

    for i, title in enumerate(titles[:MAX_RSS_ITEMS]):
        link = links[i] if i < len(links) else ""
        items.append({
            "title": title.strip(),
            "link": link.strip(),
            "source": f"rss_{source_name}",
        })

    return items


def detect_keyword_triggers(news_items: list[dict[str, Any]]) -> dict[str, list[dict]]:
    """뉴스 키워드 트리거 감지"""

    triggers: dict[str, list[dict]] = {}

    for trigger_name, patterns in NEWS_KEYWORD_PATTERNS.items():
        matched = []
        for item in news_items:
            text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
            for pattern in patterns:
                if re.search(pattern, text, re.IGNORECASE):
                    matched.append(item)
                    break
        if matched:
            triggers[trigger_name] = matched

    if triggers:
        logger.info(f"뉴스 트리거 감지: {list(triggers.keys())}")

    return triggers


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """뉴스 전체 수집 + 트리거 감지"""

    logger.info(f"뉴스 수집 시작: report_type={report_type}")

    yf_news, rss_news = await asyncio.gather(
        fetch_yfinance_news(),
        fetch_rss_news(),
        return_exceptions=True,
    )

    if isinstance(yf_news, Exception):
        logger.error(f"yfinance 뉴스 예외: {yf_news}")
        yf_news = []
    if isinstance(rss_news, Exception):
        logger.error(f"RSS 뉴스 예외: {rss_news}")
        rss_news = []

    all_news = yf_news + rss_news

    # 키워드 트리거 감지
    triggers = detect_keyword_triggers(all_news)

    return {
        "yfinance_news": yf_news,
        "rss_news": rss_news,
        "total_count": len(all_news),
        "keyword_triggers": triggers,
    }
