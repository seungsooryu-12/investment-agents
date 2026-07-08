"""
layer1_agents/quant/kis_fetcher.py
한국투자증권 Open API (KIS Developers) 기반 퀀트 스크리닝 데이터 수집.

■ 사용 API
  ① FHPST01710000  -- 국내주식 시가총액 상위 (유니버스 + 시총 필터)
  ② FHKST03010100  -- 주식 기간별 시세 (일별 OHLCV 이력, 최대 100건/페이지)
  ③ FHKST01010100  -- 현재가 (시총 보완 조회)

■ 레이트 제한
  - 실투자: 초당 20건 (0.05 s/req 권장)
  - 본 모듈: DELAY=0.055 s (여유 10%)
  - 300종목 × 3페이지(252일) = 900건 → 약 50초

■ .env 필수 항목
  KIS_APP_KEY, KIS_APP_SECRET, KIS_MODE=real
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

import httpx
import pandas as pd

# ── dotenv 로드 ──
try:
    from dotenv import load_dotenv as _load_dotenv
    _load_dotenv(
        dotenv_path=Path(__file__).parent.parent.parent.parent / ".env",
        override=False,
    )
except ImportError:
    pass

try:
    from shared.utils import get_logger
    logger = get_logger("quant.kis_fetcher")
except Exception:
    import logging
    logger = logging.getLogger("quant.kis_fetcher")
    if not logger.handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ─────────────────────────────────────────────────
# 환경 설정
# ─────────────────────────────────────────────────

KIS_APP_KEY    = os.getenv("KIS_APP_KEY", "")
KIS_APP_SECRET = os.getenv("KIS_APP_SECRET", "")
KIS_MODE       = os.getenv("KIS_MODE", "real").lower()

_BASE_REAL    = "https://openapi.koreainvestment.com:9443"
_BASE_VIRTUAL = "https://openapivts.koreainvestment.com:29443"
BASE_URL = _BASE_REAL if KIS_MODE == "real" else _BASE_VIRTUAL

HAS_KIS  = bool(KIS_APP_KEY and KIS_APP_SECRET)

# 초당 20건 제한 준수
# 날짜 슬라이딩 페이지네이션으로 종목당 3페이지 요청 → 동시 요청 수 감소 필요
# REQUEST_DELAY = 0.06 s, _KIS_SEM = 2 → 최대 2 × (1/0.06) ≈ 33 req/s 이하
# (실제 API 응답 지연 ~0.15s 포함 시 약 10-13 req/s 수준으로 안전)
REQUEST_DELAY = 0.06

# 토큰 캐시 (semiconductor kis_fetcher와 공유)
_TOKEN_CACHE = Path(__file__).parent.parent.parent.parent / ".cache" / "kis_token.json"


# ─────────────────────────────────────────────────
# OAuth2 토큰 관리 (semiconductor/crawlers/kis_fetcher.py와 동일 로직)
# ─────────────────────────────────────────────────

class _TokenCache:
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
            pass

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
            data           = resp.json()
            token          = data.get("access_token", "")
            exp_in         = int(data.get("expires_in", 86400))
            self._access_token = token
            self._expires_at   = time.time() + exp_in
            self._save_to_disk()
            logger.info(f"KIS 토큰 발급 완료 (만료: {exp_in // 3600}시간 후)")
            return token
        except Exception:
            logger.error(f"KIS 토큰 발급 실패\n{traceback.format_exc()}")
            return ""


_token_cache = _TokenCache()


def _headers(token: str, tr_id: str, tr_cont: str = "") -> dict[str, str]:
    h = {
        "Content-Type":  "application/json; charset=utf-8",
        "authorization": f"Bearer {token}",
        "appkey":        KIS_APP_KEY,
        "appsecret":     KIS_APP_SECRET,
        "tr_id":         tr_id,
        "custtype":      "P",
    }
    if tr_cont:
        h["tr_cont"] = tr_cont
    return h


# ─────────────────────────────────────────────────
# ① 시가총액 상위 종목 유니버스 수집
#    TR: FHPST01710000
#    URL: /uapi/domestic-stock/v1/ranking/market-cap
#
#    페이지당 최대 30종목 반환.
#    시총 1조(=10,000억) 미만 종목이 나오면 중단.
# ─────────────────────────────────────────────────

_TR_MARKET_CAP = "FHPST01710000"
_URL_MARKET_CAP = "/uapi/domestic-stock/v1/ranking/market-cap"


async def _fetch_universe_page(
    client: httpx.AsyncClient,
    token: str,
    fid_input_iscd: str,   # "0001"=KOSPI, "0002"=KOSDAQ
    tr_cont: str = "",
    ctx_area_fk: str = "",
    ctx_area_nk: str = "",
) -> tuple[str, dict]:
    """시가총액 상위 종목 1페이지 조회. 반환: (tr_cont_from_header, json_body)"""
    params = {
        "FID_COND_MRKT_DIV_CODE":  "J",
        "FID_COND_SCR_DIV_CODE":   "20171",
        "FID_INPUT_ISCD":          fid_input_iscd,
        "FID_DIV_CLS_CODE":        "0",
        "FID_BLNG_CLS_CODE":       "0",
        "FID_TRGT_CLS_CODE":       "111111111",
        "FID_TRGT_EXLS_CLS_CODE":  "000000000",
        "FID_INPUT_PRICE_1":       "",
        "FID_INPUT_PRICE_2":       "",
        "FID_VOL_CNT":             "",
        "FID_INPUT_DATE_1":        "",
    }
    if ctx_area_fk:
        params["CTX_AREA_FK100"] = ctx_area_fk
    if ctx_area_nk:
        params["CTX_AREA_NK100"] = ctx_area_nk

    try:
        resp = await client.get(
            f"{BASE_URL}{_URL_MARKET_CAP}",
            headers=_headers(token, _TR_MARKET_CAP, tr_cont),
            params=params,
            timeout=10.0,
        )
        resp.raise_for_status()
        # tr_cont 는 응답 헤더에 위치 (JSON body 아님)
        resp_tr_cont = resp.headers.get("tr_cont", "")
        return resp_tr_cont, resp.json()
    except Exception:
        logger.debug(f"시총 상위 조회 실패: {traceback.format_exc()}")
        return "", {}


async def fetch_kr_universe_kis(
    client: httpx.AsyncClient,
    token: str,
    min_cap_krw: int = 1_000_000_000_000,
) -> dict[str, dict]:
    """
    KOSPI + KOSDAQ 전종목을 FHPST01710000 으로 페이지네이션 수집.
    시가총액 = stck_prpr(현재가) x lstn_stcn(상장주식수) 로 계산 후 필터.

    FHPST01710000 은 거래대금 순으로 정렬되므로,
    시총 기준 조기 중단이 불가 -> 전 페이지 수집 후 클라이언트 필터.
    KOSPI ~800종목, KOSDAQ ~1700종목 -> 각 ~27/57페이지 = 총 84콜(약 5초).
    """
    universe: dict[str, dict] = {}

    for mkt_code, mkt_name in [("0001", "KOSPI"), ("0002", "KOSDAQ")]:
        tr_cont     = ""
        ctx_area_fk = ""
        ctx_area_nk = ""
        page        = 0
        mkt_count   = 0

        while True:
            page += 1
            await asyncio.sleep(REQUEST_DELAY)
            resp_tr_cont, data = await _fetch_universe_page(
                client, token, mkt_code,
                tr_cont=tr_cont,
                ctx_area_fk=ctx_area_fk,
                ctx_area_nk=ctx_area_nk,
            )

            if not data or data.get("rt_cd") != "0":
                msg = data.get("msg1", "unknown") if data else "no response"
                logger.warning(f"{mkt_name} page {page} fail: {msg}")
                break

            items = data.get("output", [])
            if not items:
                break

            for item in items:
                ticker = str(item.get("mksc_shrn_iscd", "")).zfill(6)
                if not ticker or ticker == "000000":
                    continue

                price     = int(item.get("stck_prpr", 0) or 0)
                lst_shares= int(item.get("lstn_stcn", 0) or 0)
                market_cap = price * lst_shares   # 원 단위

                if market_cap < min_cap_krw:
                    continue

                universe[ticker] = {
                    "name":       item.get("hts_kor_isnm", ticker),
                    "market_cap": market_cap,
                    "market":     "KR",
                }
                mkt_count += 1

            # 연속 조회 여부 -- tr_cont 는 응답 헤더에 있음
            if resp_tr_cont not in ("F", "M"):
                break

            tr_cont     = "N"
            ctx_area_fk = data.get("ctx_area_fk100", "")
            ctx_area_nk = data.get("ctx_area_nk100", "")

        logger.info(f"{mkt_name} universe done: {mkt_count} stocks (>= 1T KRW) in {page} pages")

    logger.info(f"KIS KR universe total: {len(universe)} stocks")
    return universe


# ─────────────────────────────────────────────────
# ② 주식 기간별 시세 (일별 OHLCV 이력)
#    TR: FHKST03010100
#    URL: /uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice
#
#    페이지당 최대 100건. tr_cont="N" 으로 연속조회.
#    기간별 조회: FID_INPUT_DATE_1 ~ FID_INPUT_DATE_2
# ─────────────────────────────────────────────────

_TR_DAILY      = "FHKST03010100"
_URL_DAILY     = "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"


async def _fetch_daily_page(
    client: httpx.AsyncClient,
    token: str,
    ticker: str,
    start_date: str,   # YYYYMMDD
    end_date: str,     # YYYYMMDD
    tr_cont: str = "",
    ctx_area_fk: str = "",
    ctx_area_nk: str = "",
    exchange: str = "KOSPI",   # 현재 미사용 (J 코드가 KOSPI/KOSDAQ 공통 지원)
) -> tuple[str, dict]:
    """주식 기간별 시세 1페이지 조회 (최대 100건). 반환: (tr_cont_from_header, json_body)"""
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",   # J = 주식 (KOSPI+KOSDAQ 공통)
        "FID_INPUT_ISCD":         ticker,
        "FID_INPUT_DATE_1":       start_date,
        "FID_INPUT_DATE_2":       end_date,
        "FID_PERIOD_DIV_CODE":    "D",
        "FID_ORG_ADJ_PRC":        "1",   # 수정주가 반영
    }
    if ctx_area_fk:
        params["CTX_AREA_FK100"] = ctx_area_fk
    if ctx_area_nk:
        params["CTX_AREA_NK100"] = ctx_area_nk

    for attempt in range(3):
        try:
            resp = await client.get(
                f"{BASE_URL}{_URL_DAILY}",
                headers=_headers(token, _TR_DAILY, tr_cont),
                params=params,
                timeout=10.0,
            )
            if resp.status_code == 429:
                # Rate limit -- 잠시 대기 후 재시도
                wait = 1.0 * (attempt + 1)
                logger.warning(f"KIS Rate Limit [{ticker}] -- {wait:.1f}초 대기 후 재시도")
                await asyncio.sleep(wait)
                continue
            resp.raise_for_status()
            # tr_cont 는 응답 헤더에 위치 (JSON body 아님)
            resp_tr_cont = resp.headers.get("tr_cont", "")
            return resp_tr_cont, resp.json()
        except Exception:
            if attempt < 2:
                await asyncio.sleep(0.5 * (attempt + 1))
                continue
            logger.debug(f"일별 시세 조회 실패 [{ticker}]: {traceback.format_exc()}")
            return "", {}


async def fetch_daily_ohlcv(
    client: httpx.AsyncClient,
    token: str,
    ticker: str,
    start_date: str,
    end_date: str,
    max_pages: int = 5,
    exchange: str = "KOSPI",
) -> Optional[pd.DataFrame]:
    """
    단일 종목 일별 OHLCV 수집 (날짜 슬라이딩 페이지네이션).

    FHKST03010100 은 tr_cont 연속조회가 아니라 날짜 슬라이딩 방식으로
    다음 페이지를 조회한다:
      - 1페이지: DATE1=start ~ DATE2=end        → 최신 100봉 반환
      - 2페이지: DATE1=start ~ DATE2=oldest-1일  → 다음 100봉 반환
      - ... (oldest < start 이 될 때까지 반복)

    exchange: "KOSPI" (FID_COND_MRKT_DIV_CODE="J") | "KOSDAQ" (="Q")
    반환: DataFrame[Open, High, Low, Close, Volume] (날짜 오름차순)
    """
    rows: list[dict] = []
    current_end = end_date   # 매 페이지마다 갱신

    for page in range(max_pages):
        # 조회 끝날짜가 시작날짜보다 앞서면 종료
        if current_end < start_date:
            break

        await asyncio.sleep(REQUEST_DELAY)
        _tr_cont_hdr, data = await _fetch_daily_page(
            client, token, ticker, start_date, current_end,
            tr_cont="",
            ctx_area_fk="",
            ctx_area_nk="",
            exchange=exchange,
        )

        if not data or data.get("rt_cd") != "0":
            break

        output2 = data.get("output2", []) or []
        if not output2:
            break

        page_rows: list[dict] = []
        for item in output2:
            dt_str = item.get("stck_bsop_date", "")
            if not dt_str or len(dt_str) != 8:
                continue
            page_rows.append({
                "date":   dt_str,
                "Open":   int(item.get("stck_oprc", 0) or 0),
                "High":   int(item.get("stck_hgpr", 0) or 0),
                "Low":    int(item.get("stck_lwpr", 0) or 0),
                "Close":  int(item.get("stck_clpr", 0) or 0),
                "Volume": int(item.get("acml_vol", 0) or 0),
            })

        if not page_rows:
            break

        rows.extend(page_rows)

        # 다음 페이지 끝날짜 = 이번 페이지 가장 오래된 날 - 1일
        oldest_dt = min(r["date"] for r in page_rows)
        oldest_d  = date(int(oldest_dt[:4]), int(oldest_dt[4:6]), int(oldest_dt[6:]))
        prev_d    = oldest_d - timedelta(days=1)
        current_end = prev_d.strftime("%Y%m%d")

        # 100봉 미만이면 더 이상 데이터 없음
        if len(page_rows) < 100:
            break

    if not rows:
        return None

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    df = df.set_index("date").sort_index()

    # 거래 정지일(거래량 0) 제거
    df = df[df["Volume"] > 0]
    return df if not df.empty else None


# ─────────────────────────────────────────────────
# ③ 배치 OHLCV 수집 (동시 요청 제한 적용)
# ─────────────────────────────────────────────────

# KIS 실투자 초당 20건 제한
# 날짜 슬라이딩 방식으로 종목당 최대 5페이지 → 동시 3개로 안전 유지
# (3 workers × 3 pages × 0.06s 간격 = 약 50건/분 ≈ 안전)
_KIS_SEM = asyncio.Semaphore(3)


async def _fetch_one_ticker(
    ticker: str,
    start_date: str,
    end_date: str,
    client: httpx.AsyncClient,
    token: str,
    exchange: str = "KOSPI",
) -> tuple[str, Optional[pd.DataFrame]]:
    async with _KIS_SEM:
        df = await fetch_daily_ohlcv(client, token, ticker, start_date, end_date, exchange=exchange)
        return ticker, df


async def fetch_kr_ohlcv_batch(
    tickers: list[str],
    trading_day: str,
    lookback_days: int = 252,
    client: Optional[httpx.AsyncClient] = None,
    token: str = "",
    universe: Optional[dict] = None,   # {ticker: {exchange: "KOSPI"|"KOSDAQ", ...}}
) -> dict[str, pd.DataFrame]:
    """
    KIS API로 복수 종목 일별 OHLCV 이력 배치 수집.

    Args:
        tickers:      종목코드 리스트
        trading_day:  기준일 YYYYMMDD (조회 종료일)
        lookback_days: 거래일 기준 필요 수 (달력일로 1.65배 요청)
        universe:     {ticker: info} 딕셔너리 (exchange 정보 추출용)
    """
    end_d   = date(int(trading_day[:4]), int(trading_day[4:6]), int(trading_day[6:]))
    start_d = end_d - timedelta(days=int(lookback_days * 1.65))
    start   = start_d.strftime("%Y%m%d")
    end     = trading_day

    logger.info(
        f"KIS OHLCV 배치 수집 -- {len(tickers)}종목, "
        f"{start} ~ {end} (목표 {lookback_days}거래일)"
    )

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(http2=False, timeout=15.0)

    if not token:
        token = await _token_cache.get(client)

    def _get_exchange(t: str) -> str:
        if universe:
            return universe.get(t, {}).get("exchange", "KOSPI")
        return "KOSPI"

    try:
        tasks  = [
            _fetch_one_ticker(t, start, end, client, token, exchange=_get_exchange(t))
            for t in tickers
        ]
        pairs  = await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        if owns_client:
            await client.aclose()

    result: dict[str, pd.DataFrame] = {}
    failed = 0
    for item in pairs:
        if isinstance(item, Exception):
            failed += 1
            continue
        ticker, df = item
        if df is not None and not df.empty:
            result[ticker] = df
        else:
            failed += 1

    logger.info(f"KIS OHLCV 완료 -- 성공 {len(result)}, 실패/없음 {failed}")
    return result


# ─────────────────────────────────────────────────
# ④ 역대 신고가 수집 (장기 이력)
#    FHKST03010100 동일 엔드포인트, 기간만 다름
# ─────────────────────────────────────────────────

async def fetch_kr_ath_batch(
    tickers: list[str],
    trading_day: str,
    years: int = 10,
    client: Optional[httpx.AsyncClient] = None,
    token: str = "",
    universe: Optional[dict] = None,
) -> dict[str, float]:
    """
    역대 신고가 (최근 N년 최고가) 배치 수집.
    이미 2년치 이력이 있으면 해당 기간의 최고가로 근사 (ATH는 통과 후보에만 호출).
    """
    end_d   = date(int(trading_day[:4]), int(trading_day[4:6]), int(trading_day[6:]))
    start_d = end_d - timedelta(days=365 * years)
    start   = start_d.strftime("%Y%m%d")

    logger.info(f"KIS ATH 배치 수집 -- {len(tickers)}종목, {years}년 이력")

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(http2=False, timeout=15.0)

    if not token:
        token = await _token_cache.get(client)

    def _get_exchange(t: str) -> str:
        if universe:
            return universe.get(t, {}).get("exchange", "KOSPI")
        return "KOSPI"

    try:
        tasks = [
            _fetch_one_ticker(t, start, trading_day, client, token, exchange=_get_exchange(t))
            for t in tickers
        ]
        pairs = await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        if owns_client:
            await client.aclose()

    result: dict[str, float] = {}
    for item in pairs:
        if isinstance(item, Exception):
            continue
        ticker, df = item
        if df is not None and "High" in df.columns and not df.empty:
            result[ticker] = float(df["High"].max())

    logger.info(f"KIS ATH 완료 -- {len(result)}/{len(tickers)}종목")
    return result


# ─────────────────────────────────────────────────
# 최근 영업일 탐색
# ─────────────────────────────────────────────────

async def find_latest_trading_day(
    client: httpx.AsyncClient,
    token: str,
    max_lookback: int = 7,
) -> Optional[str]:
    """삼성전자(005930) 현재가 조회로 최근 영업일 확인."""
    url    = f"{BASE_URL}/uapi/domestic-stock/v1/quotations/inquire-price"
    params = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "005930"}

    for i in range(max_lookback):
        d = (date.today() - timedelta(days=i)).strftime("%Y%m%d")
        try:
            await asyncio.sleep(REQUEST_DELAY)
            resp = await client.get(
                url,
                headers=_headers(token, "FHKST01010100"),
                params=params,
                timeout=8.0,
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("rt_cd") == "0" and data.get("output", {}).get("stck_prpr"):
                return d
        except Exception:
            continue

    # 폴백: 가장 최근 평일
    for i in range(max_lookback):
        d = date.today() - timedelta(days=i)
        if d.weekday() < 5:
            return d.strftime("%Y%m%d")
    return None


# ─────────────────────────────────────────────────
# 전체 KR 데이터 수집 통합 함수
# ─────────────────────────────────────────────────

def _get_kr_universe_from_fdr(
    min_cap_krw: int = 1_000_000_000_000,
) -> dict[str, dict]:
    """
    FinanceDataReader StockListing('KRX') 로 전종목 시가총액 조회 후 필터링.
    Marcap 단위: 원(KRW).

    필터링 기준:
      - 시장: KOSPI / KOSDAQ 만 (KONEX, ETF 등 제외)
      - 우선주 제외: 종목코드 끝자리 != '0' (우선주는 보통 5로 끝남)
      - ETF/ETN 제외: 종목명에 'ETF'/'ETN' 포함 여부
      - 시총 >= 1조 KRW

    반환: {ticker: {name, market_cap(원), market}}
    """
    try:
        import FinanceDataReader as fdr
        df = fdr.StockListing("KRX")
        if df is None or df.empty:
            raise ValueError("fdr StockListing 응답 없음")

        # Market 컬럼 확인 (KOSPI/KOSDAQ/KONEX/ETF 등)
        has_market_col = "Market" in df.columns

        result: dict[str, dict] = {}
        excluded = {"etf": 0, "pref": 0, "konex": 0, "low_cap": 0}

        for _, row in df.iterrows():
            code = str(row.get("Code", "")).strip().zfill(6)
            if not code or len(code) != 6:
                continue

            name = str(row.get("Name", code)).strip()

            # ── 시장 필터 (KOSPI/KOSDAQ 만) ──
            if has_market_col:
                mkt = str(row.get("Market", "")).upper()
                if mkt not in ("KOSPI", "KOSDAQ"):
                    if "KONEX" in mkt:
                        excluded["konex"] += 1
                    else:
                        excluded["etf"] += 1
                    continue

            # ── ETF/ETN 이름 필터 ──
            name_up = name.upper()
            if "ETF" in name_up or "ETN" in name_up:
                excluded["etf"] += 1
                continue

            # ── 우선주 제외: 종목코드 마지막 자리 != '0' ──
            if code[-1] != "0":
                excluded["pref"] += 1
                continue

            # ── 시총 필터 ──
            cap = int(row.get("Marcap", 0) or 0)
            if cap < min_cap_krw:
                excluded["low_cap"] += 1
                continue

            result[code] = {
                "name":       name,
                "market_cap": cap,
                "market":     "KR",
                "exchange":   mkt if has_market_col else "KOSPI",  # "KOSPI" | "KOSDAQ"
            }

        logger.info(
            f"fdr KRX 유니버스 -- {len(result)}종목 (시총 >= 1조) | "
            f"제외: ETF/ETN {excluded['etf']}, 우선주 {excluded['pref']}, "
            f"KONEX {excluded['konex']}, 시총미달 {excluded['low_cap']}"
        )
        return result
    except Exception:
        import traceback
        logger.error(f"fdr 유니버스 수집 실패\n{traceback.format_exc()}")
        return {}


async def collect_kr_data(
    min_cap_krw: int = 1_000_000_000_000,
    lookback_days: int = 252,
) -> dict:
    """
    KR 퀀트 스크리닝 데이터 수집.

    유니버스 : KRX 직접 API (전종목 시총 조회, httpx 기반)
    OHLCV    : KIS Open API FHKST03010100 (일별 시세 이력)
    ATH      : KIS Open API FHKST03010100 (장기 이력)

    반환:
      {
        "universe": {ticker: {name, market_cap, market}},
        "ohlcv":    {ticker: DataFrame},
        "trading_day": "YYYYMMDD",
      }
    실패 시 {} 반환.
    """
    if not HAS_KIS:
        logger.error(
            "KIS API 키 미설정 -- .env 파일에 아래 항목 추가 필요:\n"
            "  KIS_APP_KEY    = '앱키'\n"
            "  KIS_APP_SECRET = '앱시크릿'\n"
            "  KIS_MODE       = 'real'"
        )
        return {}

    async with httpx.AsyncClient(http2=False, timeout=15.0) as client:
        # ── 토큰 발급 ──
        token = await _token_cache.get(client)
        if not token:
            logger.error("KIS 토큰 발급 실패")
            return {}

        # ── 최근 영업일 ──
        trading_day = await find_latest_trading_day(client, token)
        if not trading_day:
            logger.error("최근 영업일 탐색 실패")
            return {}
        logger.info(f"기준 영업일: {trading_day}")

        # ── 유니버스 수집 (FinanceDataReader → KIS API 폴백) ──
        loop     = asyncio.get_event_loop()
        universe = await loop.run_in_executor(
            None, _get_kr_universe_from_fdr, min_cap_krw
        )
        if not universe:
            logger.warning("fdr 유니버스 수집 실패 → KIS API(FHPST01710000) 폴백")
            universe = await fetch_kr_universe_kis(client, token, min_cap_krw)
        if not universe:
            logger.error("KR 유니버스 수집 실패")
            return {}

        # ── OHLCV 이력 수집 (KIS API) ──
        tickers = list(universe.keys())
        ohlcv   = await fetch_kr_ohlcv_batch(
            tickers, trading_day, lookback_days,
            client=client, token=token, universe=universe,
        )

    return {
        "universe":    universe,
        "ohlcv":       ohlcv,
        "trading_day": trading_day,
    }
