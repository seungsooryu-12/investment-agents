"""
layer1_agents/semiconductor/fetcher.py
반도체 섹터 전용 데이터 수집 모듈 (풀 버전).

수집 대상:
    [기존] 1. 미국 반도체 주가 + ETF (yfinance)
    [기존] 2. FRED 거시 지표 (PCE, PPI, 산업생산지수, 금리)
    [기존] 3. 환율 (USD/KRW, USD/TWD, JPY)
    [신규] 4. 국내 반도체 테마별 시세 (0순위: KIS API → pykrx → KRX 직접 API)
    [신규] 5. 외국인/기관 수급 (KIS API / KRX API)
    [신규] 6. 글로벌 벤치마크 (SOX, ADR, 글로벌 반도체 종목)
    [신규] 7. 학계/산업 동향 (arXiv + RSS)
    [신규] 8. 증권사 리서치 리포트 (네이버 금융 파싱 + PDF)
"""

from __future__ import annotations

import asyncio
import traceback
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from shared.data_fetcher import fetch_fred, fetch_yfinance
from shared.utils import get_env, get_logger, today_str

load_dotenv()

logger = get_logger("semiconductor.fetcher")

# ──────────────────────────────────────────────
# 미국 종목 설정 (기존 유지)
# ──────────────────────────────────────────────

US_TICKERS  = ["NVDA", "AMD", "INTC", "QCOM", "AVGO", "AMAT", "LRCX", "MU", "TSM"]
ETF_TICKERS = ["SOXX", "SMH", "XLK"]
FX_TICKERS  = ["USDKRW=X", "USDTWD=X", "USDJPY=X", "DX-Y.NYB"]

FRED_SERIES: dict[str, str] = {
    "pce":             "PCE",
    "core_pce":        "PCEPILFE",
    "ppi":             "PPIACO",
    "industrial_prod": "INDPRO",
    "us_10y":          "DGS10",
    "us_2y":           "DGS2",
    "yield_spread":    "T10Y2Y",
}


# ──────────────────────────────────────────────
# [기존] 미국 주가 + ETF 수집
# ──────────────────────────────────────────────

async def fetch_stock_data(period: str = "10d") -> dict[str, Any]:
    """미국 반도체 종목 + 섹터 ETF 주가 (yfinance)."""
    tickers = US_TICKERS + ETF_TICKERS
    logger.info(f"미국 주가 수집 — {len(tickers)}개 티커")
    try:
        data = await fetch_yfinance(tickers, period=period, interval="1d")
        logger.info(f"미국 주가 수집 완료 — {len(data)}개")
        return data
    except Exception:
        logger.error(f"미국 주가 수집 실패\n{traceback.format_exc()}")
        return {}


async def fetch_fx_data() -> dict[str, Any]:
    """환율 데이터 (yfinance)."""
    try:
        return await fetch_yfinance(FX_TICKERS, period="10d", interval="1d")
    except Exception:
        logger.error(f"환율 수집 실패\n{traceback.format_exc()}")
        return {}


async def fetch_macro_data() -> dict[str, Any]:
    """FRED 거시 지표."""
    result: dict[str, Any] = {}
    tasks = {key: fetch_fred(sid, limit=5) for key, sid in FRED_SERIES.items()}
    gathered = await asyncio.gather(*tasks.values(), return_exceptions=True)
    for key, val in zip(tasks.keys(), gathered):
        result[key] = None if isinstance(val, Exception) else val
    ok = sum(1 for v in result.values() if v)
    logger.info(f"FRED 수집 완료 — {ok}/{len(result)}개")
    return result


async def fetch_news_sentiment() -> dict[str, Any]:
    """Finnhub 뉴스 감성 (API 키 있을 때만)."""
    try:
        from shared.data_fetcher import fetch_json
        finnhub_key = get_env("FINNHUB_API_KEY")
        if not finnhub_key:
            return {}
        data = await fetch_json(
            "https://finnhub.io/api/v1/news-sentiment",
            params={"symbol": "NVDA", "token": finnhub_key},
        )
        return {"nvda_sentiment": data} if data else {}
    except Exception:
        return {}


# ──────────────────────────────────────────────
# [신규] 국내 반도체 테마 시세 (KRX API + 네이버)
# ──────────────────────────────────────────────

async def fetch_kr_themes() -> dict[str, Any]:
    """
    국내 반도체 16개 테마별 시세 + 수급 수집.

    수집 우선순위:
        0순위: KIS Open API (한국투자증권 — .env에 KIS_APP_KEY 설정 시)
        1순위: pykrx (안정적 — pandas 기반, 세션 관리 내부 처리)
        2순위: FinanceDataReader / KRX 직접 API + NaverFinanceCrawler (폴백)
    """
    from layer1_agents.semiconductor.stock_master import (
        FIXED_THEMES, DYNAMIC_THEMES,
    )
    all_themes = {**FIXED_THEMES, **DYNAMIC_THEMES}

    # ── 0순위: KIS Open API ──
    try:
        from layer1_agents.semiconductor.crawlers.kis_fetcher import (
            fetch_kr_themes_kis, HAS_KIS,
        )
        if HAS_KIS:
            logger.info("국내 테마 수집 — KIS Open API 사용 (0순위)")
            result = await fetch_kr_themes_kis(all_themes)
            if result and result.get("themes"):
                total_stocks = sum(len(t["stocks"]) for t in result["themes"])
                logger.info(
                    f"KIS 수집 완료 — {len(result['themes'])}개 테마, "
                    f"{total_stocks}개 종목"
                )
                return result
            logger.warning("KIS 수집 결과 없음 — pykrx로 폴백")
    except Exception:
        logger.warning(f"KIS 경로 실패 — pykrx로 폴백\n{traceback.format_exc()}")

    # ── 1순위: pykrx ──
    try:
        from layer1_agents.semiconductor.crawlers.pykrx_fetcher import (
            fetch_kr_themes_pykrx, HAS_PYKRX,
        )
        if HAS_PYKRX:
            logger.info("국내 테마 수집 — pykrx 사용 (1순위)")
            result = fetch_kr_themes_pykrx(all_themes)
            if result:
                total_stocks = sum(len(t["stocks"]) for t in result.get("themes", []))
                logger.info(
                    f"pykrx 수집 완료 — {len(result.get('themes', []))}개 테마, "
                    f"{total_stocks}개 종목"
                )
                return result
            logger.warning("pykrx 수집 결과 없음 — KRX 직접 API로 폴백")
    except Exception:
        logger.warning(f"pykrx 경로 실패 — KRX 직접 API로 폴백\n{traceback.format_exc()}")

    # ── 2순위: FinanceDataReader / KRX 직접 API + NaverFinanceCrawler ──
    try:
        from layer1_agents.semiconductor.stock_master import get_all_stocks
        from layer1_agents.semiconductor.crawlers.naver_finance import (
            NaverFinanceCrawler, InvestorFlowCrawler,
        )
        from layer1_agents.semiconductor.crawlers.krx_api import (
            find_latest_trading_day,
        )

        logger.info("국내 테마 수집 — KRX 직접 API 사용")
        crawler = NaverFinanceCrawler(request_delay=0.3)
        theme_results = await crawler.get_theme_data(all_themes, use_krx=True)

        trading_day = find_latest_trading_day(max_lookback=5)
        investor_data: dict = {}
        if trading_day:
            all_codes = list(get_all_stocks().keys())
            investor_data = InvestorFlowCrawler.fetch_investor_flow(
                all_codes, trading_day
            )

        themes_dict = []
        for t in theme_results:
            stocks_list = []
            for s in t.stocks:
                inv = investor_data.get(s.code, {})
                stocks_list.append({
                    "code":        s.code,
                    "name":        s.name,
                    "price":       s.price,
                    "change":      s.change,
                    "change_pct":  s.change_pct,
                    "volume":      s.volume,
                    "market_cap":  s.market_cap,
                    "foreign_net": inv.get("foreign_net"),
                    "inst_net":    inv.get("inst_net"),
                })
            themes_dict.append({
                "theme_name":     t.theme_name,
                "avg_change_pct": t.avg_change_pct,
                "is_trending":    t.is_trending,
                "top_gainer": {"name": t.top_gainer.name, "change_pct": t.top_gainer.change_pct} if t.top_gainer else None,
                "top_loser":  {"name": t.top_loser.name,  "change_pct": t.top_loser.change_pct}  if t.top_loser  else None,
                "stocks": stocks_list,
            })

        logger.info(
            f"KRX 직접 API 수집 완료 — {len(themes_dict)}개 테마, "
            f"{sum(len(t['stocks']) for t in themes_dict)}개 종목"
        )
        return {
            "themes":         themes_dict,
            "investor_flows": investor_data,
            "trading_day":    trading_day,
        }

    except ImportError as e:
        logger.warning(f"KRX 크롤러 import 실패: {e}")
        return {}
    except Exception:
        logger.error(f"국내 테마 수집 전체 실패\n{traceback.format_exc()}")
        return {}


# ──────────────────────────────────────────────
# [신규] 글로벌 벤치마크 (SOX, ADR, 글로벌 반도체)
# ──────────────────────────────────────────────

async def fetch_global_benchmark(kr_prices: dict | None = None) -> dict[str, Any]:
    """
    SOX 지수, 미국 반도체 ADR, 글로벌 종목 벤치마크 수집.
    GlobalBenchmarkCrawler 활용 (yfinance 기반).
    """
    try:
        from layer1_agents.semiconductor.crawlers.global_benchmark import (
            GlobalBenchmarkCrawler,
        )

        logger.info("글로벌 벤치마크 수집 시작")
        gb = GlobalBenchmarkCrawler(lookback_days=10)
        snapshot = gb.fetch_full_snapshot(
            krx_prices=kr_prices or {},
            include_global=True,
        )

        if snapshot is None:
            return {}

        result = {
            "sox": None,
            "global_semis": [],
            "macro": [],
            "kr_adrs": [],
        }

        if snapshot.sox:
            s = snapshot.sox
            result["sox"] = {
                "ticker": s.ticker,
                "name": s.name,
                "close": s.close,
                "change_pct": s.change_pct,
                "volume": s.volume,
            }

        for item in snapshot.global_semis:
            result["global_semis"].append({
                "ticker": item.ticker,
                "name": item.name,
                "close": item.close,
                "change_pct": item.change_pct,
            })

        for item in snapshot.macro:
            result["macro"].append({
                "ticker": item.ticker,
                "name": item.name,
                "close": item.close,
                "change_pct": item.change_pct,
            })

        for item in snapshot.kr_adrs:
            result["kr_adrs"].append({
                "ticker": item.ticker,
                "name": item.name,
                "close": item.close,
                "change_pct": item.change_pct,
            })

        logger.info(
            f"글로벌 벤치마크 수집 완료 — "
            f"global={len(result['global_semis'])}개, "
            f"macro={len(result['macro'])}개"
        )
        return result

    except ImportError as e:
        logger.warning(f"글로벌 벤치마크 import 실패: {e}")
        return {}
    except Exception:
        logger.error(f"글로벌 벤치마크 수집 실패\n{traceback.format_exc()}")
        return {}


# ──────────────────────────────────────────────
# [신규] 학계/산업 동향 (arXiv + RSS)
# ──────────────────────────────────────────────

async def fetch_academic_trends() -> dict[str, Any]:
    """arXiv 논문 + 산업 RSS 피드에서 반도체 동향 수집."""
    try:
        from layer1_agents.semiconductor.crawlers.academic_trend import (
            SemiTrendCrawler,
        )

        logger.info("학계/산업 동향 수집 시작")
        crawler = SemiTrendCrawler(
            arxiv_max_per_query=8,
            days_back=7,
            min_relevance=10.0,
        )
        report = await crawler.fetch_all()

        if not report or not report.papers:
            return {}

        top_papers = report.get_top_papers(5)
        papers_list = [
            {
                "title": p.title,
                "authors": p.authors[:3],
                "source": p.source,
                "date": str(p.date),
                "relevance_score": p.relevance_score,
                "keywords": p.keywords[:5],
                "url": p.url,
            }
            for p in top_papers
        ]

        logger.info(f"학계 동향 수집 완료 — {len(papers_list)}건")
        return {
            "papers": papers_list,
            "total_count": report.total_papers,
            "top_keywords": report.top_keywords[:10] if report.top_keywords else [],
        }

    except ImportError as e:
        logger.warning(f"학계 동향 import 실패: {e}")
        return {}
    except Exception:
        logger.error(f"학계 동향 수집 실패\n{traceback.format_exc()}")
        return {}


# ──────────────────────────────────────────────
# [신규] 증권사 리서치 리포트
# ──────────────────────────────────────────────

async def fetch_research_reports() -> dict[str, Any]:
    """네이버 금융 리서치 + PDF 파싱으로 증권사 리포트 수집."""
    try:
        from layer1_agents.semiconductor.crawlers.research_report import (
            ResearchCollector,
        )

        # PDF 저장 경로 (outputs 폴더 하위)
        pdf_dir = Path(__file__).parent.parent.parent / "outputs" / "pdfs" / "semiconductor"
        pdf_dir.mkdir(parents=True, exist_ok=True)

        logger.info("증권사 리서치 리포트 수집 시작")
        collector = ResearchCollector(
            days_back=3,
            download_pdfs=False,   # 속도 우선 — PDF 다운로드 생략
            parse_pdfs=False,
            pdf_save_dir=str(pdf_dir),
            semi_only=True,
        )
        digest = await collector.collect_all()

        if not digest or not digest.reports:
            return {}

        reports_list = []
        for r in digest.reports[:10]:
            reports_list.append({
                "title": r.title,
                "stock_name": r.stock_name,
                "broker": r.broker,
                "analyst": r.analyst,
                "date": r.date,
                "opinion": r.opinion,
                "target_price": r.target_price,
                "prev_target_price": r.prev_target_price,
                "target_changed": r.target_changed,
                "opinion_changed": r.opinion_changed,
            })

        target_changes = [
            {
                "stock_name": r.stock_name,
                "broker": r.broker,
                "target_price": r.target_price,
                "prev_target_price": r.prev_target_price,
                "target_change_pct": r.target_change_pct,
                "opinion": r.opinion,
            }
            for r in (digest.target_changes or [])[:5]
        ]

        logger.info(f"리서치 리포트 수집 완료 — {len(reports_list)}건")
        return {
            "reports": reports_list,
            "target_changes": target_changes,
            "total_count": len(digest.reports),
        }

    except ImportError as e:
        logger.warning(f"리서치 리포트 import 실패: {e}")
        return {}
    except Exception:
        logger.error(f"리서치 리포트 수집 실패\n{traceback.format_exc()}")
        return {}


# ──────────────────────────────────────────────
# 메인 수집 함수 (agent.py 에서 호출)
# ──────────────────────────────────────────────

async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """
    반도체 에이전트 전체 데이터 병렬 수집.

    기존 (yfinance + FRED) + 신규 (KRX + 글로벌 + 학계 + 리서치) 통합.

    Args:
        report_type: daily | weekly | monthly

    Returns:
        dict: 모든 수집 데이터
    """
    period = {"daily": "10d", "weekly": "30d", "monthly": "90d"}.get(report_type, "10d")

    logger.info(
        f"[semiconductor] 전체 수집 시작 — type={report_type}, period={period}"
    )

    # ── 병렬 수집 ──
    (
        us_stocks,
        fx,
        macro,
        news,
        kr_themes,
        academic,
        research,
    ) = await asyncio.gather(
        fetch_stock_data(period=period),
        fetch_fx_data(),
        fetch_macro_data(),
        fetch_news_sentiment(),
        fetch_kr_themes(),
        fetch_academic_trends(),
        fetch_research_reports(),
        return_exceptions=True,
    )

    def _safe(val: Any, name: str, default: Any = {}) -> Any:
        if isinstance(val, Exception):
            logger.error(f"[{name}] 수집 예외: {val}")
            return default
        return val or default

    us_stocks_safe = _safe(us_stocks, "us_stocks")
    fx_safe        = _safe(fx, "fx")
    macro_safe     = _safe(macro, "macro")
    news_safe      = _safe(news, "news")
    kr_themes_safe = _safe(kr_themes, "kr_themes")
    academic_safe  = _safe(academic, "academic", {})
    research_safe  = _safe(research, "research", {})

    # ── 글로벌 벤치마크: KR 가격 먼저 수집 후 전달 ──
    kr_prices: dict[str, float] = {}
    for theme in kr_themes_safe.get("themes", []):
        for s in theme.get("stocks", []):
            if s.get("code") and s.get("price"):
                kr_prices[s["code"]] = float(s["price"])

    global_bm = await fetch_global_benchmark(kr_prices=kr_prices)

    raw: dict[str, Any] = {
        # 기존 데이터
        "stocks":          us_stocks_safe,   # 미국 반도체 + ETF (yfinance)
        "fx":              fx_safe,           # 환율 (yfinance)
        "macro":           macro_safe,        # FRED 거시 지표
        "news_sentiment":  news_safe,         # Finnhub 뉴스 감성
        # 신규 데이터
        "kr_themes":       kr_themes_safe.get("themes", []),      # 국내 16개 테마
        "investor_flows":  kr_themes_safe.get("investor_flows", {}),  # 수급
        "global_benchmark": global_bm,        # SOX + 글로벌 반도체
        "academic_trends": academic_safe,     # arXiv + RSS
        "research_reports": research_safe,    # 증권사 리포트
        "meta": {
            "report_type": report_type,
            "fetch_date":  today_str(),
            "trading_day": kr_themes_safe.get("trading_day"),
            "tickers": {
                "us":  US_TICKERS,
                "etf": ETF_TICKERS,
                "fx":  FX_TICKERS,
            },
        },
    }

    # 수집 결과 요약 로그
    theme_count = len(raw["kr_themes"])
    paper_count = len(raw["academic_trends"].get("papers", []))
    report_count = len(raw["research_reports"].get("reports", []))
    sox_ok = "✓" if raw["global_benchmark"].get("sox") else "✗"

    logger.info(
        f"[semiconductor] 수집 완료 — "
        f"US종목={len(us_stocks_safe)}개, "
        f"KR테마={theme_count}개, "
        f"SOX={sox_ok}, "
        f"학계={paper_count}건, "
        f"리서치={report_count}건"
    )
    return raw
