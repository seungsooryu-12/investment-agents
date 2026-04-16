"""
layer1_agents/semiconductor/crawlers/kis_fetcher.py
한국투자증권 Open API (KIS Developers) 기반 국내 주식 시세 + 수급 수집.

■ 특징
  - OAuth2 액세스 토큰 자동 갱신 (만료 24시간, 디스크 캐시)
  - 종목별 단건 REST API + 비동기 배치 처리 (REQUEST_DELAY 조절로 초당 20건 제한 준수)
  - pykrx / fdr 없어도 독립 동작 (httpx만 필요)
  - 모의투자(virtual) / 실투자(real) 전환 가능

■ 사전 준비 (.env 설정)
  KIS_APP_KEY    = "PSxxxxxxxx..."   # KIS Developers 앱 키
  KIS_APP_SECRET = "..."             # KIS Developers 앱 시크릿
  KIS_MODE       = "real"            # real(실투자) 또는 virtual(모의투자)

■ API 문서
  https://apiportal.koreainvestment.com
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import traceback
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

# ── dotenv 최우선 로드 (모듈 레벨 os.getenv 전에 반드시 실행) ──
try:
    from dotenv import load_dotenv as _load_dotenv
    _load_dotenv(
        dotenv_path=Path(__file__).parent.parent.parent.parent / ".env",
        override=False,   # 이미 설정된 환경변수는 유지
    )
except ImportError:
    pass   # python-dotenv 미설치 환경에서도 동작

import httpx

# shared.utils는 import 실패 가능성이 있으므로 안전하게 처리
try:
    from shared.utils import get_logger
    logger = get_logger("semiconductor.kis_fetcher")
except Exception:
    import logging
    logger = logging.getLogger("semiconductor.kis_fetcher")
    if not logger.handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ──────────────────────────────────────────────
# 설정 (dotenv 로드 후 os.getenv 호출)
# ──────────────────────────────────────────────

KIS_APP_KEY    = os.getenv("KIS_APP_KEY", "")
KIS_APP_SECRET = os.getenv("KIS_APP_SECRET", "")
KIS_MODE       = os.getenv("KIS_MODE", "real").lower()   # "real" | "virtual"

# 실투자 / 모의투자 엔드포인트
_BASE_REAL    = "https://openapi.koreainvestment.com:9443"
_BASE_VIRTUAL = "https://openapivts.koreainvestment.com:29443"

BASE_URL = _BASE_REAL if KIS_MODE == "real" else _BASE_VIRTUAL
HAS_KIS  = bool(KIS_APP_KEY and KIS_APP_SECRET)

# 배치 딜레이 — KIS 실투자 API 초당 20건 제한 준수 (0.08 s/req ≒ 12건/초)
REQUEST_DELAY = 0.08

# 토큰 캐시 파일
_TOKEN_CACHE = Path(__file__).parent.parent.parent.parent / ".cache" / "kis_token.json"

# tr_id — 실투자/모의투자 공통
_TRID_PRICE    = "FHKST01010100"   # 현재가 조회
_TRID_INVESTOR = "FHKST01010900"   # 투자자별 매매동향


# ──────────────────────────────────────────────
# OAuth2 토큰 관리
# ──────────────────────────────────────────────

class _TokenCache:
    """액세스 토큰 발급 + 디스크 캐시 (24시간 유효)."""

    def __init__(self) -> None:
        self._access_token: str = ""
        self._expires_at: float = 0.0

    def _load_from_disk(self) -> bool:
        try:
            if _TOKEN_CACHE.exists():
                data = json.loads(_TOKEN_CACHE.read_text(encoding="utf-8"))
                if data.get("expires_at", 0) > time.time() + 300:
                    self._access_token = data["access_token"]
                    self._expires_at   = data["expires_at"]
                    logger.debug("KIS 토큰 캐시 로드 성공")
                    return True
        except Exception:
            pass
        return False

    def _save_to_disk(self) -> None:
        try:
            _TOKEN_CACHE.parent.mkdir(parents=True, exist_ok=True)
            _TOKEN_CACHE.write_text(
                json.dumps({"access_token": self._access_token, "expires_at": self._expires_at}),
                encoding="utf-8",
            )
        except Exception:
            logger.warning("KIS 토큰 캐시 저장 실패")

    async def get(self, client: httpx.AsyncClient) -> str:
        if self._access_token and time.time() < self._expires_at - 300:
            return self._access_token
        if self._load_from_disk():
            return self._access_token
        return await self._issue(client)

    async def _issue(self, client: httpx.AsyncClient) -> str:
        url  = f"{BASE_URL}/oauth2/tokenP"
        body = {
            "grant_type": "client_credentials",
            "appkey":     KIS_APP_KEY,
            "appsecret":  KIS_APP_SECRET,
        }
        try:
            resp = await client.post(url, json=body, timeout=10.0)
            resp.raise_for_status()
            data    = resp.json()
            token   = data.get("access_token", "")
            exp_in  = int(data.get("expires_in", 86400))
            self._access_token = token
            self._expires_at   = time.time() + exp_in
            self._save_to_disk()
            logger.info(f"KIS 토큰 발급 완료 (만료: {exp_in // 3600}시간 후)")
            return token
        except Exception:
            logger.error(f"KIS 토큰 발급 실패\n{traceback.format_exc()}")
            return ""


_token_cache = _TokenCache()


# ──────────────────────────────────────────────
# 단건 API 호출
# ──────────────────────────────────────────────

def _build_headers(token: str, tr_id: str) -> dict[str, str]:
    return {
        "Content-Type":  "application/json; charset=utf-8",
        "authorization": f"Bearer {token}",
        "appkey":        KIS_APP_KEY,
        "appsecret":     KIS_APP_SECRET,
        "tr_id":         tr_id,
        "custtype":      "P",
    }


async def _get_current_price(
    client: httpx.AsyncClient,
    token: str,
    stock_code: str,
) -> dict:
    """국내 주식 현재가 조회 (FHKST01010100)."""
    url    = f"{BASE_URL}/uapi/domestic-stock/v1/quotations/inquire-price"
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": stock_code}
    try:
        resp = await client.get(
            url,
            headers=_build_headers(token, _TRID_PRICE),
            params=params,
            timeout=8.0,
        )
        resp.raise_for_status()
        output = resp.json().get("output", {})
        close  = int(output.get("stck_prpr", 0) or 0)
        if not output or close == 0:
            return {}
        return {
            "name":       output.get("hts_kor_isnm", stock_code),
            "open":       int(output.get("stck_oprc", 0) or 0),
            "high":       int(output.get("stck_hgpr", 0) or 0),
            "low":        int(output.get("stck_lwpr", 0) or 0),
            "close":      close,
            "volume":     int(output.get("acml_vol", 0) or 0),
            "change_pct": float(output.get("prdy_ctrt", 0.0) or 0.0),
            "market_cap": 0,
        }
    except Exception:
        logger.debug(f"현재가 조회 실패 [{stock_code}]: {traceback.format_exc()}")
        return {}


async def _get_investor_flow(
    client: httpx.AsyncClient,
    token: str,
    stock_code: str,
    trading_day: str,
) -> dict:
    """투자자별 매매동향 조회 (FHKST01010900). trading_day: YYYYMMDD"""
    url    = f"{BASE_URL}/uapi/domestic-stock/v1/quotations/inquire-investor"
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD":         stock_code,
        "FID_INPUT_DATE_1":       trading_day,
        "FID_INPUT_DATE_2":       trading_day,
        "FID_PERIOD_DIV_CODE":    "D",
    }
    try:
        resp = await client.get(
            url,
            headers=_build_headers(token, _TRID_INVESTOR),
            params=params,
            timeout=8.0,
        )
        resp.raise_for_status()
        outputs = resp.json().get("output", [])
        if not outputs:
            return {}
        row = outputs[0] if isinstance(outputs, list) else outputs
        return {
            "foreign_net":    int(row.get("frgn_ntby_qty", 0) or 0),
            "inst_net":       int(row.get("orgn_ntby_qty", 0) or 0),
            "individual_net": int(row.get("indv_ntby_qty", 0) or 0),
        }
    except Exception:
        logger.debug(f"수급 조회 실패 [{stock_code}]: {traceback.format_exc()}")
        return {}


# ──────────────────────────────────────────────
# 영업일 확인 (삼성전자로 probe)
# ──────────────────────────────────────────────

async def _find_latest_trading_day_kis(
    client: httpx.AsyncClient,
    token: str,
    max_lookback: int = 7,
) -> Optional[str]:
    for i in range(max_lookback):
        d = (date.today() - timedelta(days=i)).strftime("%Y%m%d")
        result = await _get_current_price(client, token, "005930")
        if result:
            return d
        await asyncio.sleep(REQUEST_DELAY)
    return None


# ──────────────────────────────────────────────
# 배치 수집
# ──────────────────────────────────────────────

async def _fetch_all_stocks_batch(
    stock_codes: list[str],
    trading_day: str,
) -> tuple[dict[str, dict], dict[str, dict]]:
    """현재가 + 수급을 순차 배치 수집. KIS 초당 20건 제한 준수."""
    ohlcv_map: dict[str, dict]    = {}
    investor_map: dict[str, dict] = {}

    async with httpx.AsyncClient(http2=False) as client:
        token = await _token_cache.get(client)
        if not token:
            logger.error("KIS 토큰 발급 실패 — 수집 중단")
            return {}, {}

        for i, code in enumerate(stock_codes, 1):
            price_data = await _get_current_price(client, token, code)
            if price_data:
                price_data["date"] = trading_day
                ohlcv_map[code]    = price_data
            await asyncio.sleep(REQUEST_DELAY)

            inv_data = await _get_investor_flow(client, token, code, trading_day)
            if inv_data:
                inv_data["date"]   = trading_day
                investor_map[code] = inv_data
            await asyncio.sleep(REQUEST_DELAY)

            if i % 10 == 0:
                logger.info(f"KIS 수집 진행 — {i}/{len(stock_codes)}종목")

    logger.info(
        f"KIS 배치 완료 — 시세:{len(ohlcv_map)}종목, 수급:{len(investor_map)}종목"
    )
    return ohlcv_map, investor_map


# ──────────────────────────────────────────────
# 테마 집계 (pykrx_fetcher 없을 때 내장)
# ──────────────────────────────────────────────

def _build_theme_results_local(
    ohlcv: dict[str, dict],
    investor: dict[str, dict],
    all_themes: dict[str, list[str]],
) -> list[dict]:
    results = []
    for theme_name, codes in all_themes.items():
        stocks = []
        for code in codes:
            if code not in ohlcv:
                continue
            s   = ohlcv[code]
            inv = investor.get(code, {})
            stocks.append({
                "code":        code,
                "name":        s.get("name", code),
                "price":       s.get("close", 0),
                "change_pct":  s.get("change_pct", 0.0),
                "volume":      s.get("volume", 0),
                "market_cap":  s.get("market_cap", 0),
                "foreign_net": inv.get("foreign_net"),
                "inst_net":    inv.get("inst_net"),
            })
        if not stocks:
            continue

        avg_chg = round(sum(s["change_pct"] for s in stocks) / len(stocks), 2)
        by_chg  = sorted(stocks, key=lambda s: s["change_pct"], reverse=True)
        results.append({
            "theme_name":     theme_name,
            "avg_change_pct": avg_chg,
            "is_trending":    abs(avg_chg) >= 2.0,
            "top_gainer": {"name": by_chg[0]["name"],  "change_pct": by_chg[0]["change_pct"]},
            "top_loser":  {"name": by_chg[-1]["name"], "change_pct": by_chg[-1]["change_pct"]},
            "stocks":         stocks,
        })

    results.sort(key=lambda t: t["avg_change_pct"], reverse=True)
    return results


# ──────────────────────────────────────────────
# 메인 엔트리포인트
# ──────────────────────────────────────────────

async def fetch_kr_themes_kis(all_themes: dict[str, list[str]]) -> dict:
    """
    KIS Open API로 국내 반도체 테마별 시세 + 수급 수집.

    Args:
        all_themes: {테마명: [종목코드, ...]}  (stock_master.py 기준)

    Returns:
        {"themes": [...], "investor_flows": {...}, "trading_day": "YYYYMMDD"}
        실패 시 {} 반환.
    """
    if not HAS_KIS:
        logger.warning(
            "KIS API 키 미설정 — .env에 KIS_APP_KEY / KIS_APP_SECRET 추가 필요"
        )
        return {}

    all_codes: list[str] = list(dict.fromkeys(
        code for codes in all_themes.values() for code in codes
    ))
    logger.info(f"KIS 수집 시작 — {len(all_codes)}종목, {len(all_themes)}테마")

    # 영업일 확인
    trading_day: Optional[str] = None
    try:
        async with httpx.AsyncClient() as probe:
            token = await _token_cache.get(probe)
            if token:
                trading_day = await _find_latest_trading_day_kis(probe, token)
    except Exception:
        pass

    if not trading_day:
        trading_day = date.today().strftime("%Y%m%d")
        logger.warning(f"KIS 영업일 확인 실패 — 오늘 날짜 사용: {trading_day}")

    # 배치 수집
    try:
        ohlcv, investor = await _fetch_all_stocks_batch(all_codes, trading_day)
    except Exception:
        logger.error(f"KIS 배치 수집 예외\n{traceback.format_exc()}")
        return {}

    if not ohlcv:
        logger.warning("KIS OHLCV 수집 결과 없음")
        return {}

    # 테마 집계
    try:
        from layer1_agents.semiconductor.crawlers.pykrx_fetcher import build_theme_results
        themes = build_theme_results(ohlcv, investor, all_themes)
    except Exception:
        themes = _build_theme_results_local(ohlcv, investor, all_themes)

    logger.info(
        f"KIS 테마 집계 완료 — {len(themes)}개 테마, "
        f"트렌딩: {sum(1 for t in themes if t.get('is_trending'))}개"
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

    # .env가 이미 파일 상단에서 로드되었으므로 추가 작업 불필요
    # HAS_KIS, KIS_APP_KEY 등은 모듈 로드 시점에 이미 설정됨

    print(f"KIS_MODE : {KIS_MODE}")
    print(f"BASE_URL : {BASE_URL}")
    print(f"HAS_KIS  : {HAS_KIS}")
    print(f"APP_KEY  : {'설정됨 (' + KIS_APP_KEY[:8] + '...)' if KIS_APP_KEY else '❌ 미설정'}")

    if not HAS_KIS:
        print("\n❌ KIS_APP_KEY / KIS_APP_SECRET 미설정")
        print("   .env에 아래 항목을 추가하세요:")
        print("   KIS_APP_KEY    = '앱키'")
        print("   KIS_APP_SECRET = '앱시크릿'")
        print("   KIS_MODE       = 'real'")
        sys.exit(1)

    from layer1_agents.semiconductor.stock_master import FIXED_THEMES, DYNAMIC_THEMES
    all_themes = {**FIXED_THEMES, **DYNAMIC_THEMES}

    print(f"\n📡 KIS API 테마 수집 테스트 ({len(all_themes)}개 테마)...")
    result = asyncio.run(fetch_kr_themes_kis(all_themes))

    if not result:
        print("❌ 수집 실패")
        sys.exit(1)

    print(f"\n✅ 영업일: {result['trading_day']}")
    print(f"✅ 테마:   {len(result['themes'])}개")
    print(f"✅ 수급:   {len(result['investor_flows'])}종목\n")

    print(f"{'테마':<14} {'평균등락':>8}  {'트렌딩':>4}  상위종목")
    print("─" * 55)
    for t in result["themes"]:
        flag   = "🔥" if t["is_trending"] else "  "
        gainer = t["top_gainer"]["name"] if t.get("top_gainer") else "-"
        print(f"{t['theme_name']:<14} {t['avg_change_pct']:>+7.2f}%  {flag}  {gainer}")
