"""
layer1_agents/semiconductor/crawlers/pykrx_fetcher.py
국내 KRX 반도체 테마 시세 + 수급 수집.

백엔드 우선순위:
  1순위: pykrx       — Python 3.11/3.12 venv에서 권장 (가장 안정적)
  2순위: FinanceDataReader (fdr) — Python 3.14 호환, OHLCV 수집
  2순위 수급: KRX 직접 API (krx_api.py, httpx 기반) — 외국인/기관 순매수

Python 3.14 이슈:
  pykrx는 numpy<2.0 의존 → Python 3.14 휠 없음 → 소스 빌드에 MSVC 필요
  → fdr(finance-datareader)을 대신 사용: numpy 버전 제약 없음, Python 3.14 OK
"""

from __future__ import annotations

import traceback
from datetime import date, timedelta
from typing import Optional

from shared.utils import get_logger

logger = get_logger("semiconductor.kr_fetcher")


# ──────────────────────────────────────────────
# 백엔드 가용성 확인
# ──────────────────────────────────────────────

def _has(pkg: str) -> bool:
    try:
        __import__(pkg)
        return True
    except ImportError:
        return False

HAS_PYKRX = _has("pykrx")
HAS_FDR   = _has("FinanceDataReader")


# ──────────────────────────────────────────────
# 최근 영업일 탐색
# ──────────────────────────────────────────────

def find_latest_trading_day(max_lookback: int = 7) -> Optional[str]:
    """최근 영업일 YYYYMMDD 반환. pykrx → fdr 순으로 시도."""

    if HAS_PYKRX:
        from pykrx import stock as krx
        for i in range(max_lookback):
            d = (date.today() - timedelta(days=i)).strftime("%Y%m%d")
            try:
                df = krx.get_market_ohlcv(d, market="KOSPI")
                if not df.empty:
                    return d
            except Exception:
                continue

    elif HAS_FDR:
        import FinanceDataReader as fdr
        # fdr: 삼성전자 데이터로 최근 영업일 확인
        for i in range(max_lookback):
            d = (date.today() - timedelta(days=i))
            d_str = d.strftime("%Y-%m-%d")
            try:
                df = fdr.DataReader("005930", d_str, d_str)
                if not df.empty:
                    return d.strftime("%Y%m%d")
            except Exception:
                continue

    # 폴백: krx_api.py
    try:
        from layer1_agents.semiconductor.crawlers.krx_api import find_latest_trading_day as krx_find
        return krx_find(max_lookback)
    except Exception:
        pass

    return None


# ──────────────────────────────────────────────
# 전종목 OHLCV 수집
# ──────────────────────────────────────────────

def fetch_market_ohlcv(trading_day: str) -> dict[str, dict]:
    """
    전종목 OHLCV 수집. pykrx → fdr StockListing → krx_api 순으로 시도.
    반환: {종목코드: {name, open, high, low, close, volume, change_pct, market_cap}}
    """

    # ── 1순위: pykrx ──
    if HAS_PYKRX:
        try:
            return _fetch_ohlcv_pykrx(trading_day)
        except Exception:
            logger.warning(f"pykrx OHLCV 실패 — fdr로 폴백\n{traceback.format_exc()}")

    # ── 2순위: FinanceDataReader StockListing ──
    if HAS_FDR:
        try:
            return _fetch_ohlcv_fdr(trading_day)
        except Exception:
            logger.warning(f"fdr OHLCV 실패 — krx_api로 폴백\n{traceback.format_exc()}")

    # ── 3순위: KRX 직접 API ──
    try:
        from layer1_agents.semiconductor.crawlers.krx_api import fetch_market_ohlcv as krx_ohlcv
        logger.info(f"krx_api 직접 호출 — {trading_day}")
        return krx_ohlcv(trading_day)
    except Exception:
        logger.error(f"모든 OHLCV 백엔드 실패\n{traceback.format_exc()}")
        return {}


def _fetch_ohlcv_pykrx(trading_day: str) -> dict[str, dict]:
    from pykrx import stock as krx

    df_ohlcv = krx.get_market_ohlcv(trading_day, market="ALL")
    if df_ohlcv.empty:
        return {}

    df_cap = krx.get_market_cap(trading_day, market="ALL")

    name_map: dict[str, str] = {}
    for mkt in ["KOSPI", "KOSDAQ"]:
        try:
            tickers = krx.get_market_ticker_list(trading_day, market=mkt)
            for t in tickers:
                name_map[t] = krx.get_market_ticker_name(t)
        except Exception:
            pass

    results: dict[str, dict] = {}
    for code in df_ohlcv.index:
        row = df_ohlcv.loc[code]
        close = int(row.get("종가", 0))
        if close == 0:
            continue
        cap_row = df_cap.loc[code] if code in df_cap.index else None
        market_cap = int(cap_row.get("시가총액", 0)) // 100_000_000 if cap_row is not None else 0
        results[code] = {
            "name":       name_map.get(code, code),
            "open":       int(row.get("시가", 0)),
            "high":       int(row.get("고가", 0)),
            "low":        int(row.get("저가", 0)),
            "close":      close,
            "volume":     int(row.get("거래량", 0)),
            "change_pct": float(row.get("등락률", 0.0)),
            "market_cap": market_cap,
            "date":       trading_day,
        }
    logger.info(f"pykrx OHLCV 완료 — {trading_day}, {len(results)}종목")
    return results


def _fetch_ohlcv_fdr(trading_day: str) -> dict[str, dict]:
    """
    FinanceDataReader StockListing으로 전종목 당일 시세 수집.
    fdr.StockListing('KRX')는 최신 종가 + 등락률이 포함된 전종목 리스트를 반환.
    """
    import FinanceDataReader as fdr

    logger.info("fdr StockListing 수집 시작")
    df = fdr.StockListing("KRX")
    if df is None or df.empty:
        return {}

    results: dict[str, dict] = {}
    for _, row in df.iterrows():
        code = str(row.get("Code", "")).zfill(6)
        if not code or len(code) != 6:
            continue

        close = int(row.get("Close", 0) or 0)
        if close == 0:
            continue

        # fdr 컬럼명: Code, Name, Close, Changes, ChagesRatio(등락률), Open, High, Low, Volume, Marcap
        change_pct = float(row.get("ChagesRatio", 0.0) or 0.0)
        market_cap = int(row.get("Marcap", 0) or 0) // 100_000_000  # 원 → 억원

        results[code] = {
            "name":       str(row.get("Name", code)),
            "open":       int(row.get("Open", 0) or 0),
            "high":       int(row.get("High", 0) or 0),
            "low":        int(row.get("Low", 0) or 0),
            "close":      close,
            "volume":     int(row.get("Volume", 0) or 0),
            "change_pct": change_pct,
            "market_cap": market_cap,
            "date":       trading_day,
        }

    logger.info(f"fdr OHLCV 완료 — {len(results)}종목")
    return results


# ──────────────────────────────────────────────
# 외국인 / 기관 순매수 (KRX 직접 API — numpy 불필요)
# ──────────────────────────────────────────────

def fetch_investor_trading(trading_day: str) -> dict[str, dict]:
    """
    외국인·기관 순매수 수집.
    pykrx 있으면 pykrx, 없으면 KRX 직접 API (httpx, numpy 불필요).
    """
    if HAS_PYKRX:
        try:
            return _fetch_investor_pykrx(trading_day)
        except Exception:
            logger.warning(f"pykrx 수급 실패 — krx_api로 폴백")

    # KRX 직접 API 폴백 (httpx 기반, Python 3.14 OK)
    try:
        from layer1_agents.semiconductor.crawlers.krx_api import fetch_investor_trading as krx_inv
        result = krx_inv(trading_day)
        logger.info(f"krx_api 수급 완료 — {len(result)}종목")
        return result
    except Exception:
        logger.warning(f"수급 수집 전체 실패\n{traceback.format_exc()}")
        return {}


def _fetch_investor_pykrx(trading_day: str) -> dict[str, dict]:
    from pykrx import stock as krx

    df = krx.get_market_trading_volume_by_investor(trading_day, trading_day, "ALL")
    if df is None or df.empty:
        return {}

    results: dict[str, dict] = {}
    for code in df.index:
        row = df.loc[code]
        results[code] = {
            "foreign_net":    int(row.get("외국인", 0)),
            "inst_net":       int(row.get("기관합계", 0)),
            "individual_net": int(row.get("개인", 0)),
            "date":           trading_day,
        }
    logger.info(f"pykrx 수급 완료 — {len(results)}종목")
    return results


# ──────────────────────────────────────────────
# 테마별 집계
# ──────────────────────────────────────────────

def build_theme_results(
    ohlcv: dict[str, dict],
    investor: dict[str, dict],
    all_themes: dict[str, list[str]],
) -> list[dict]:
    """종목별 OHLCV + 수급을 stock_master 기준 16개 테마로 집계."""
    theme_results = []

    for theme_name, codes in all_themes.items():
        stocks_in_theme = []
        for code in codes:
            if code not in ohlcv:
                continue
            s   = ohlcv[code]
            inv = investor.get(code, {})
            stocks_in_theme.append({
                "code":        code,
                "name":        s["name"],
                "price":       s["close"],
                "change_pct":  s["change_pct"],
                "volume":      s["volume"],
                "market_cap":  s["market_cap"],
                "foreign_net": inv.get("foreign_net"),
                "inst_net":    inv.get("inst_net"),
            })

        if not stocks_in_theme:
            continue

        avg_chg = round(
            sum(s["change_pct"] for s in stocks_in_theme) / len(stocks_in_theme), 2
        )
        by_chg = sorted(stocks_in_theme, key=lambda s: s["change_pct"], reverse=True)

        theme_results.append({
            "theme_name":     theme_name,
            "avg_change_pct": avg_chg,
            "is_trending":    abs(avg_chg) >= 2.0,
            "top_gainer": {"name": by_chg[0]["name"],  "change_pct": by_chg[0]["change_pct"]},
            "top_loser":  {"name": by_chg[-1]["name"], "change_pct": by_chg[-1]["change_pct"]},
            "stocks":         stocks_in_theme,
        })

    theme_results.sort(key=lambda t: t["avg_change_pct"], reverse=True)
    return theme_results


# ──────────────────────────────────────────────
# 통합 수집 (fetcher.py 에서 호출)
# ──────────────────────────────────────────────

def fetch_kr_themes_pykrx(all_themes: dict[str, list[str]]) -> dict:
    """
    국내 KRX 테마 시세 + 수급 통합 수집.
    백엔드: pykrx → fdr → krx_api 자동 폴백.
    """
    if not HAS_PYKRX and not HAS_FDR:
        logger.warning(
            "pykrx / finance-datareader 미설치\n"
            "  → pip install finance-datareader  (Python 3.14 호환)\n"
            "  → pip install pykrx               (Python 3.11/3.12 권장)"
        )
        # krx_api 직접 경로는 fetch_market_ohlcv 안에서 자동 시도됨

    trading_day = find_latest_trading_day()
    if not trading_day:
        logger.warning("최근 영업일 탐색 실패")
        return {}

    ohlcv    = fetch_market_ohlcv(trading_day)
    investor = fetch_investor_trading(trading_day)

    if not ohlcv:
        logger.warning("OHLCV 수집 실패 — 국내 테마 건너뜀")
        return {}

    themes = build_theme_results(ohlcv, investor, all_themes)
    logger.info(
        f"KR 테마 집계 완료 — {len(themes)}개 테마, "
        f"트렌딩: {sum(1 for t in themes if t['is_trending'])}개"
    )
    return {
        "themes":         themes,
        "investor_flows": investor,
        "trading_day":    trading_day,
    }


# ──────────────────────────────────────────────
# CLI 단독 테스트
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent.parent.parent))

    print(f"백엔드 상태: pykrx={HAS_PYKRX}, fdr={HAS_FDR}")
    if not HAS_PYKRX and not HAS_FDR:
        print("❌ 설치 필요:")
        print("   pip install finance-datareader   # Python 3.14 OK")
        print("   pip install pykrx                # Python 3.11/3.12 권장")
        sys.exit(1)

    from layer1_agents.semiconductor.stock_master import FIXED_THEMES, DYNAMIC_THEMES
    all_themes = {**FIXED_THEMES, **DYNAMIC_THEMES}

    print(f"\n📡 KR 테마 수집 테스트 ({len(all_themes)}개 테마)...")
    result = fetch_kr_themes_pykrx(all_themes)

    if not result:
        print("❌ 수집 실패")
        sys.exit(1)

    print(f"✅ 영업일: {result['trading_day']}")
    print(f"✅ 테마:   {len(result['themes'])}개")
    print(f"✅ 수급:   {len(result['investor_flows'])}종목\n")

    print(f"{'테마':<12} {'평균등락':>8}  {'트렌딩':>4}  상위종목")
    print("─" * 50)
    for t in result["themes"]:
        flag   = "🔥" if t["is_trending"] else "  "
        gainer = t["top_gainer"]["name"] if t.get("top_gainer") else "-"
        print(f"{t['theme_name']:<12} {t['avg_change_pct']:>+7.2f}%  {flag}  {gainer}")
