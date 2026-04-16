"""
layer1_agents/quant/screener.py
6개 조건 스크리닝 엔진 (순수 pandas 계산, Claude API 불필요).

조건:
  C1: 60봉 내 신저가 대비 현재가 >= +100%
  C2: 60봉 내 52주(252봉) 최고 거래량 달성 1회 이상
  C3: 현재 종가 > 20봉전 종가
  C4: 역대 신고가 대비 현재가 0% ~ -15%
  C5: 오늘 등락률 > 60봉전 등락률
  C6: 시가총액 >= KR 1조원 / US 1bn USD
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from shared.utils import get_logger

logger = get_logger("quant.screener")

# ─────────────────────────────────────────────────
# 데이터 클래스
# ─────────────────────────────────────────────────

@dataclass
class ConditionResult:
    passed: bool
    value: Optional[float]     # 실제 계산값
    threshold: Optional[float] # 기준값
    detail: str                # 사람이 읽을 수 있는 설명


@dataclass
class ScreenResult:
    ticker: str
    name: str
    market: str                # "KR" | "US"
    close: float
    market_cap: float
    conditions: dict[str, ConditionResult] = field(default_factory=dict)
    passed_all: bool = False
    passed_count: int = 0

    def __post_init__(self) -> None:
        self.passed_count = sum(1 for c in self.conditions.values() if c.passed)
        self.passed_all   = self.passed_count == 6


# ─────────────────────────────────────────────────
# 개별 조건 계산 함수
# ─────────────────────────────────────────────────

def c1_low_breakout(df: pd.DataFrame) -> ConditionResult:
    """
    ① 60봉 내 신저가 대비 현재 종가 >= +100%
    60봉 저점 = 최근 60거래일의 Low 최솟값
    """
    if len(df) < 60:
        return ConditionResult(
            passed=False, value=None, threshold=100.0,
            detail=f"데이터 부족 ({len(df)}봉 < 60봉)"
        )

    window   = df.tail(60)
    low_col  = "Low" if "Low" in df.columns else df.columns[2]
    close_col = "Close" if "Close" in df.columns else df.columns[3]

    low_60  = float(window[low_col].min())
    current = float(df[close_col].iloc[-1])

    if low_60 <= 0:
        return ConditionResult(
            passed=False, value=None, threshold=100.0,
            detail="저가 0 이하 (데이터 오류)"
        )

    pct = (current / low_60 - 1.0) * 100.0
    return ConditionResult(
        passed=pct >= 100.0,
        value=round(pct, 1),
        threshold=100.0,
        detail=f"60봉 저점 대비 {pct:+.1f}% (저점 {low_60:,.0f})",
    )


def c2_volume_52w_high(df: pd.DataFrame) -> ConditionResult:
    """
    ② 60봉 내 52주(252봉) 최고 거래량 달성 1회 이상
    rolling 252 최대 거래량과 비교.
    """
    if "Volume" not in df.columns:
        return ConditionResult(passed=False, value=None, threshold=None, detail="Volume 컬럼 없음")

    min_p = min(252, len(df))
    if min_p < 60:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 60봉)"
        )

    vol = df["Volume"]
    vol_52w_max = vol.rolling(window=252, min_periods=min_p).max()

    last_60_vol     = vol.iloc[-60:]
    last_60_52w_max = vol_52w_max.iloc[-60:]

    achieved = bool((last_60_vol >= last_60_52w_max).any())
    peak_vol  = int(last_60_vol.max())
    ref_vol   = int(vol_52w_max.iloc[-1]) if not pd.isna(vol_52w_max.iloc[-1]) else 0

    return ConditionResult(
        passed=achieved,
        value=float(peak_vol),
        threshold=float(ref_vol),
        detail=f"60봉 내 52주 최고거래량 {'달성' if achieved else '미달성'} (최대 {peak_vol:,})",
    )


def c3_price_momentum(df: pd.DataFrame) -> ConditionResult:
    """
    ③ 현재 종가 > 20봉전 종가
    """
    close_col = "Close" if "Close" in df.columns else df.columns[3]

    if len(df) < 21:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 21봉)"
        )

    current  = float(df[close_col].iloc[-1])
    past_20  = float(df[close_col].iloc[-21])

    if past_20 <= 0:
        return ConditionResult(passed=False, value=None, threshold=None, detail="20봉전 종가 0")

    pct = (current / past_20 - 1.0) * 100.0
    return ConditionResult(
        passed=current > past_20,
        value=round(current, 2),
        threshold=round(past_20, 2),
        detail=f"현재 {current:,.2f} vs 20봉전 {past_20:,.2f} ({pct:+.1f}%)",
    )


def c4_ath_proximity(current_close: float, all_time_high: float) -> ConditionResult:
    """
    ④ 역대 신고가 대비 현재가 0% ~ -15%
    (신고가 경신 시에도 통과 = drawdown >= 0)
    """
    if all_time_high <= 0:
        return ConditionResult(
            passed=False, value=None, threshold=-15.0,
            detail="역대 신고가 데이터 없음"
        )

    drawdown = (current_close - all_time_high) / all_time_high * 100.0
    passed   = -15.0 <= drawdown  # drawdown > 0 (신고가 경신)도 통과

    return ConditionResult(
        passed=passed,
        value=round(drawdown, 2),
        threshold=-15.0,
        detail=f"신고가({all_time_high:,.2f}) 대비 {drawdown:+.1f}%",
    )


def c5_return_trend(df: pd.DataFrame) -> ConditionResult:
    """
    ⑤ 오늘 등락률 > 60봉전 등락률
    등락률 = (종가 - 전일 종가) / 전일 종가 × 100
    """
    close_col = "Close" if "Close" in df.columns else df.columns[3]

    if len(df) < 62:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 62봉)"
        )

    c0 = float(df[close_col].iloc[-1])
    c1 = float(df[close_col].iloc[-2])
    c60 = float(df[close_col].iloc[-61])
    c61 = float(df[close_col].iloc[-62])

    if c1 <= 0 or c61 <= 0:
        return ConditionResult(passed=False, value=None, threshold=None, detail="이전 종가 0 (데이터 오류)")

    today_ret = (c0 - c1) / c1 * 100.0
    day60_ret = (c60 - c61) / c61 * 100.0

    return ConditionResult(
        passed=today_ret > day60_ret,
        value=round(today_ret, 2),
        threshold=round(day60_ret, 2),
        detail=f"오늘 {today_ret:+.2f}% vs 60봉전 {day60_ret:+.2f}%",
    )


def c6_market_cap(market_cap: float, market: str) -> ConditionResult:
    """
    ⑥ 시가총액 >= KR 1조원 / US 1bn USD
    """
    if market == "KR":
        threshold = 1_000_000_000_000  # 1조원
        unit      = "조원"
        value_disp = market_cap / 1_000_000_000_000
        thr_disp   = 1.0
    else:
        threshold = 1_000_000_000  # $1B
        unit      = "bn USD"
        value_disp = market_cap / 1_000_000_000
        thr_disp   = 1.0

    passed = market_cap >= threshold
    return ConditionResult(
        passed=passed,
        value=round(value_disp, 2),
        threshold=thr_disp,
        detail=f"시총 {value_disp:.2f}{unit} (기준 {thr_disp}{unit})",
    )


# ─────────────────────────────────────────────────
# 스크리닝 엔진
# ─────────────────────────────────────────────────

class ScreeningEngine:

    def screen_ticker_no_ath(
        self,
        ticker: str,
        name: str,
        market: str,
        df: pd.DataFrame,
        market_cap: float,
    ) -> ScreenResult:
        """C1, C2, C3, C5, C6 만 계산 (ATH 불필요 -- 1차 필터)."""
        conditions = {
            "C1": c1_low_breakout(df),
            "C2": c2_volume_52w_high(df),
            "C3": c3_price_momentum(df),
            "C5": c5_return_trend(df),
            "C6": c6_market_cap(market_cap, market),
        }
        close_col = "Close" if "Close" in df.columns else df.columns[3]
        close = float(df[close_col].iloc[-1]) if not df.empty else 0.0

        result = ScreenResult(
            ticker=ticker, name=name, market=market,
            close=close, market_cap=market_cap,
            conditions=conditions,
        )
        result.passed_count = sum(1 for c in conditions.values() if c.passed)
        result.passed_all   = False  # C4 미포함이므로 항상 False
        return result

    def apply_c4(
        self,
        result: ScreenResult,
        all_time_high: float,
    ) -> ScreenResult:
        """C4(역대 신고가 근접)를 기존 ScreenResult에 추가."""
        result.conditions["C4"] = c4_ath_proximity(result.close, all_time_high)
        result.passed_count = sum(1 for c in result.conditions.values() if c.passed)
        result.passed_all   = (result.passed_count == 6)
        return result

    async def screen_all(
        self,
        kr_data: dict[str, dict],
        us_data: dict[str, dict],
    ) -> list[ScreenResult]:
        """
        전체 종목 스크리닝.

        2-pass:
          1차: C1+C2+C3+C5+C6 (빠른 필터, ATH 불필요)
          2차: 1차 통과 종목만 ATH 수집 → C4 적용
        """
        from layer1_agents.quant.fetcher import fetch_ath_kr, fetch_ath_us

        all_results: list[ScreenResult] = []

        # ── 1차 필터 ──
        pre_pass_kr: list[ScreenResult] = []
        pre_pass_us: list[ScreenResult] = []

        for ticker, info in kr_data.items():
            r = self.screen_ticker_no_ath(
                ticker=ticker,
                name=info.get("name", ticker),
                market="KR",
                df=info["df"],
                market_cap=float(info.get("market_cap", 0)),
            )
            if r.passed_count == 5:  # C1~C3, C5, C6 모두 통과
                pre_pass_kr.append(r)
            else:
                all_results.append(r)

        for ticker, info in us_data.items():
            r = self.screen_ticker_no_ath(
                ticker=ticker,
                name=info.get("name", ticker),
                market="US",
                df=info["df"],
                market_cap=float(info.get("market_cap", 0) or 0),
            )
            if r.passed_count == 5:
                pre_pass_us.append(r)
            else:
                all_results.append(r)

        logger.info(
            f"1차 필터 -- KR {len(pre_pass_kr)}종목, US {len(pre_pass_us)}종목 C4 대상"
        )

        # ── 2차: ATH 수집 + C4 적용 ──
        if pre_pass_kr:
            trading_day = ""
            # kr_data 중 첫 번째 df에서 최신 날짜 추출
            first_df = next(iter(kr_data.values()))["df"]
            if not first_df.empty:
                last_dt = first_df.index[-1]
                trading_day = pd.Timestamp(last_dt).strftime("%Y%m%d")

            kr_tickers = [r.ticker for r in pre_pass_kr]
            ath_kr     = await fetch_ath_kr(kr_tickers, trading_day)

            for r in pre_pass_kr:
                ath = ath_kr.get(r.ticker, 0.0)
                self.apply_c4(r, ath)
                all_results.append(r)

        if pre_pass_us:
            us_tickers = [r.ticker for r in pre_pass_us]
            ath_us     = await fetch_ath_us(us_tickers)

            for r in pre_pass_us:
                ath = ath_us.get(r.ticker, 0.0)
                self.apply_c4(r, ath)
                all_results.append(r)

        # 통과 종목 우선, 그 다음 조건 통과 수 내림차순
        all_results.sort(key=lambda r: (not r.passed_all, -r.passed_count))

        passing = [r for r in all_results if r.passed_all]
        logger.info(
            f"스크리닝 완료 -- KR {sum(1 for r in passing if r.market=='KR')}종목, "
            f"US {sum(1 for r in passing if r.market=='US')}종목 최종 통과"
        )
        return all_results
