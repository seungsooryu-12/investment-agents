"""
KRX 직접 API 크롤러 (pykrx 대체)
- pykrx 없이 KRX 서버 직접 호출
- 의존성: httpx만 필요 (numpy/pandas 불필요)
- 전종목 OHLCV, 시가총액, 외국인/기관 수급
"""

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False


# ──────────────────────────────────────────────
# KRX API 엔드포인트
# ──────────────────────────────────────────────
KRX_URL = "http://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
    "Referer": "http://data.krx.co.kr/contents/MDC/MDI/mdiLoader/index.cmd",
    "Origin": "http://data.krx.co.kr",
}


def _parse_int(s: str) -> int:
    """'1,234,567' → 1234567"""
    if not s or s == "-":
        return 0
    return int(s.replace(",", "").replace("+", "").replace("-", "").strip() or "0")


def _parse_float(s: str) -> float:
    """'1.23' or '-0.45' → float"""
    if not s or s == "-":
        return 0.0
    return float(s.replace(",", "").strip() or "0")


# ──────────────────────────────────────────────
# 전종목 시세 (OHLCV + 등락률)
# ──────────────────────────────────────────────
def fetch_market_ohlcv(
    target_date: str = "",
    market: str = "ALL",
) -> dict[str, dict]:
    """
    KRX 전종목 시세 조회 (pykrx.get_market_ohlcv 대체)

    target_date: 'YYYYMMDD' (빈값이면 오늘)
    market: 'ALL', 'KOSPI', 'KOSDAQ'
    반환: {종목코드: {open, high, low, close, volume, change_pct, market_cap}}
    """
    if not HAS_HTTPX:
        print("❌ httpx 미설치: pip install httpx")
        return {}

    if not target_date:
        target_date = date.today().strftime("%Y%m%d")

    mkt_id = {"ALL": "ALL", "KOSPI": "STK", "KOSDAQ": "KSQ"}.get(market, "ALL")

    payload = {
        "bld": "dbms/MDC/STAT/standard/MDCSTAT01501",
        "locale": "ko_KR",
        "mktId": mkt_id,
        "trdDd": target_date,
        "share": "1",
        "money": "1",
        "csvxls_is498": "false",
    }

    try:
        resp = httpx.post(
            KRX_URL,
            data=payload,
            headers=HEADERS,
            timeout=15.0,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"  ✗ KRX API 호출 실패: {e}")
        return {}

    items = data.get("OutBlock_1", [])
    if not items:
        return {}

    results = {}
    for item in items:
        code = item.get("ISU_SRT_CD", "")  # 종목 단축코드
        if not code or not re.match(r'^\d{6}$', code):
            continue

        close = _parse_int(item.get("TDD_CLSPRC", "0"))
        if close == 0:
            continue

        open_p = _parse_int(item.get("TDD_OPNPRC", "0"))
        high = _parse_int(item.get("TDD_HGPRC", "0"))
        low = _parse_int(item.get("TDD_LWPRC", "0"))
        volume = _parse_int(item.get("ACC_TRDVOL", "0"))
        change_val = _parse_int(item.get("CMPPREVDD_PRC", "0"))
        market_cap = _parse_int(item.get("MKTCAP", "0"))

        # 등락 방향
        fluc = item.get("FLUC_TP_CD", "")
        if fluc == "5":  # 하락
            change_val = -abs(change_val)

        # 등락률 계산
        prev_close = close - change_val
        change_pct = round(change_val / prev_close * 100, 2) if prev_close else 0.0

        results[code] = {
            "name": item.get("ISU_ABBRV", ""),
            "open": open_p,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "change": change_val,
            "change_pct": change_pct,
            "market_cap": round(market_cap / 100_000_000) if market_cap else 0,  # 억원
            "date": target_date,
        }

    return results


# ──────────────────────────────────────────────
# 외국인/기관 순매수
# ──────────────────────────────────────────────
def fetch_investor_trading(
    target_date: str = "",
    market: str = "ALL",
) -> dict[str, dict]:
    """
    외국인/기관 투자자별 순매수 조회

    반환: {종목코드: {foreign_net, inst_net, individual_net}}
    """
    if not HAS_HTTPX:
        return {}

    if not target_date:
        target_date = date.today().strftime("%Y%m%d")

    mkt_id = {"ALL": "ALL", "KOSPI": "STK", "KOSDAQ": "KSQ"}.get(market, "ALL")

    payload = {
        "bld": "dbms/MDC/STAT/standard/MDCSTAT02301",
        "locale": "ko_KR",
        "mktId": mkt_id,
        "trdDd": target_date,
        "inqTpCd": "2",  # 순매수
        "share": "1",
        "money": "1",
        "csvxls_isNo": "false",
    }

    try:
        resp = httpx.post(
            KRX_URL,
            data=payload,
            headers=HEADERS,
            timeout=15.0,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"  ✗ 투자자 데이터 실패: {e}")
        return {}

    items = data.get("OutBlock_1", [])
    results = {}

    for item in items:
        code = item.get("ISU_SRT_CD", "")
        if not code or not re.match(r'^\d{6}$', code):
            continue

        results[code] = {
            "foreign_net": _parse_int(item.get("FRGN_NETBID_STK", "0")),
            "inst_net": _parse_int(item.get("ORGN_NETBID_STK", "0")),
            "individual_net": _parse_int(item.get("INDV_NETBID_STK", "0")),
            "date": target_date,
        }

    return results


# ──────────────────────────────────────────────
# 최근 영업일 찾기
# ──────────────────────────────────────────────
def find_latest_trading_day(max_lookback: int = 7) -> Optional[str]:
    """최근 영업일 찾기 (YYYYMMDD 반환)"""
    for i in range(max_lookback):
        d = (date.today() - timedelta(days=i)).strftime("%Y%m%d")
        data = fetch_market_ohlcv(d)
        if data:
            return d
    return None


# ──────────────────────────────────────────────
# 특정 종목 리스트만 조회 (효율적)
# ──────────────────────────────────────────────
def fetch_stocks(
    stock_codes: list[str],
    target_date: str = "",
) -> dict[str, dict]:
    """
    특정 종목 코드 리스트만 필터링해서 반환
    전체 시장 데이터를 한번 호출 후 필터 (KRX API는 종목별 호출 불가)
    """
    all_data = fetch_market_ohlcv(target_date)
    if not all_data:
        return {}

    return {
        code: all_data[code]
        for code in stock_codes
        if code in all_data
    }


# ──────────────────────────────────────────────
# CLI 테스트
# ──────────────────────────────────────────────
if __name__ == "__main__":
    print("=== KRX 직접 API 테스트 ===\n")

    # 최근 영업일 찾기
    print("📅 최근 영업일 검색 중...")
    trading_day = find_latest_trading_day()

    if not trading_day:
        print("❌ 최근 7일간 데이터 없음")
    else:
        print(f"✅ 최근 영업일: {trading_day}\n")

        # 전종목 시세
        print("📊 전종목 시세 조회 중...")
        ohlcv = fetch_market_ohlcv(trading_day)
        print(f"   총 {len(ohlcv)}종목\n")

        # 주요 반도체 종목
        test_stocks = {
            "005930": "삼성전자",
            "000660": "SK하이닉스",
            "042700": "한미반도체",
            "036930": "주성엔지니어링",
            "240810": "원익IPS",
            "095340": "ISC",
            "011790": "SKC",
        }

        print(f"{'종목':<14} {'종가':>10} {'등락률':>8} {'거래량':>14} {'시총(억)':>10}")
        print("-" * 60)

        for code, name in test_stocks.items():
            if code in ohlcv:
                d = ohlcv[code]
                print(
                    f"{name:<14} "
                    f"{d['close']:>10,}원 "
                    f"{d['change_pct']:>+7.2f}% "
                    f"{d['volume']:>14,} "
                    f"{d['market_cap']:>10,}"
                )
            else:
                print(f"{name:<14} ❌ 데이터 없음")

        # 수급
        print(f"\n📈 외국인/기관 수급 조회 중...")
        inv = fetch_investor_trading(trading_day)
        print(f"   {len(inv)}종목 수급 데이터\n")

        if inv:
            print(f"{'종목':<14} {'외국인':>12} {'기관':>12}")
            print("-" * 42)
            for code, name in test_stocks.items():
                if code in inv:
                    d = inv[code]
                    print(
                        f"{name:<14} "
                        f"{d['foreign_net']:>+12,} "
                        f"{d['inst_net']:>+12,}"
                    )

    print("\n✅ KRX 직접 API 테스트 완료")
