"""
layer1_agents/quant/strategies/strategy_1.py
전략 S1: 6-Factor 모멘텀 돌파 전략 — 장 마감 Daily 스크리닝 (국내 전용)

조건 정의
---------
  ① 60봉 내 신저가 대비 현재가 +100% 이상   → 저점 대비 2배 이상 상승 (강한 추세 반전)
  ② 60봉 내 52주 최고 거래량 달성 1회 이상   → 거래량 폭발 확인 (수급 유입)
  ③ 현재 종가 > 20봉전 종가                 → 단기(1개월) 상승 추세 유지
  ④ 역대 신고가 대비 현재가 0% ~ -15%        → 신고가 근접 구간 (저항 돌파 임박)
  ⑤ 현재 등락률 > 60봉전 등락률              → 모멘텀 개선 (가속도 상승)
  ⑥ 시가총액 국내 ≥ 1조원 / 미국 ≥ $1B      → 유동성 기준 (소형주 제거)

사용 방법
---------
  strategy = Strategy1()
  result = strategy.screen(ticker, name, market, df, market_cap, ath=ath_price)
"""

from __future__ import annotations

import pandas as pd

from layer1_agents.quant.strategies.base_strategy import (
    BaseStrategy,
    ConditionResult,
    StrategyResult,
)

try:
    from shared.utils import get_logger
    logger = get_logger("quant.strategy_1")
except Exception:
    import logging
    logger = logging.getLogger("quant.strategy_1")


# ─────────────────────────────────────────────────
# 조건 함수 (순수 pandas, 외부 의존성 없음)
# ─────────────────────────────────────────────────

def _get_close(df: pd.DataFrame) -> str:
    """Close 컬럼명 반환 (컬럼명이 다를 경우 대비)."""
    return "Close" if "Close" in df.columns else df.columns[3]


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

    low_col   = "Low" if "Low" in df.columns else df.columns[2]
    close_col = _get_close(df)

    low_60  = float(df[low_col].tail(60).min())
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


def c2_volume_explosion(df: pd.DataFrame) -> ConditionResult:
    """
    ② 60봉 내 52주(252봉) 최고 거래량 달성 1회 이상
    rolling 252 최대 거래량과 비교.
    """
    if "Volume" not in df.columns:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail="Volume 컬럼 없음"
        )

    n = len(df)
    min_p = min(252, n)
    if min_p < 60:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({n}봉 < 60봉)"
        )

    vol = df["Volume"]
    # min_periods=1 사용: 252봉 미만 이력에서도 NaN 없이 가용 이력 최고값 사용
    # (실데이터 시작 구간 및 소규모 테스트 데이터 대응)
    vol_52w_max = vol.rolling(window=252, min_periods=1).max()

    last_60_vol      = vol.iloc[-60:]
    last_60_52w_max  = vol_52w_max.iloc[-60:]

    # 각 봉: 해당 봉의 거래량이 직전 252봉(포함) 중 최고인지 확인
    achieved = bool((last_60_vol >= last_60_52w_max).any())
    peak_vol  = int(last_60_vol.max())
    ref_vol   = int(vol_52w_max.iloc[-1]) if not pd.isna(vol_52w_max.iloc[-1]) else 0

    return ConditionResult(
        passed=achieved,
        value=float(peak_vol),
        threshold=float(ref_vol),
        detail=f"60봉 내 52주 최고거래량 {'달성 ✅' if achieved else '미달성 ❌'} "
               f"(최대 {peak_vol:,} vs 기준 {ref_vol:,})",
    )


def c3_price_trend(df: pd.DataFrame) -> ConditionResult:
    """
    ③ 현재 종가 > 20봉전 종가 (단기 1개월 상승 추세)
    """
    close_col = _get_close(df)

    if len(df) < 21:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 21봉)"
        )

    current = float(df[close_col].iloc[-1])
    past_20 = float(df[close_col].iloc[-21])

    if past_20 <= 0:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail="20봉전 종가 0 (데이터 오류)"
        )

    pct = (current / past_20 - 1.0) * 100.0
    return ConditionResult(
        passed=current > past_20,
        value=round(pct, 1),
        threshold=0.0,
        detail=f"현재 {current:,.0f} vs 20봉전 {past_20:,.0f} ({pct:+.1f}%)",
    )


def c4_ath_proximity(current_close: float, all_time_high: float) -> ConditionResult:
    """
    ④ 역대 신고가 대비 현재가 0% ~ -15%
    신고가 경신(drawdown > 0) 시에도 통과.
    """
    if all_time_high <= 0:
        return ConditionResult(
            passed=False, value=None, threshold=-15.0,
            detail="역대 신고가 데이터 없음 (ATH 미수집)"
        )

    drawdown = (current_close - all_time_high) / all_time_high * 100.0
    passed   = drawdown >= -15.0   # 신고가 경신(>0)도 통과

    return ConditionResult(
        passed=passed,
        value=round(drawdown, 2),
        threshold=-15.0,
        detail=f"신고가({all_time_high:,.0f}) 대비 {drawdown:+.2f}%",
    )


def c5_momentum_acceleration(df: pd.DataFrame) -> ConditionResult:
    """
    ⑤ 오늘 등락률 > 60봉전 등락률 (모멘텀 가속 개선)
    등락률 = (종가 - 전일 종가) / 전일 종가 × 100
    """
    close_col = _get_close(df)

    if len(df) < 62:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 62봉)"
        )

    c0  = float(df[close_col].iloc[-1])    # 오늘 종가
    c1  = float(df[close_col].iloc[-2])    # 전일 종가
    c60 = float(df[close_col].iloc[-61])   # 60봉전 종가
    c61 = float(df[close_col].iloc[-62])   # 61봉전 종가

    if c1 <= 0 or c61 <= 0:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail="이전 종가 0 (데이터 오류)"
        )

    today_ret = (c0 - c1) / c1 * 100.0
    day60_ret = (c60 - c61) / c61 * 100.0

    return ConditionResult(
        passed=today_ret > day60_ret,
        value=round(today_ret, 2),
        threshold=round(day60_ret, 2),
        detail=f"오늘 등락률 {today_ret:+.2f}% vs 60봉전 {day60_ret:+.2f}%",
    )


def c6_market_cap_filter(market_cap: float, market: str) -> ConditionResult:
    """
    ⑥ 시가총액 KR ≥ 1조원 / US ≥ $1B (유동성 기준)
    """
    if market == "KR":
        threshold  = 1_000_000_000_000   # 1조원
        val_disp   = market_cap / 1_000_000_000_000
        unit       = "조원"
        thr_disp   = 1.0
    else:
        threshold  = 1_000_000_000       # $1B
        val_disp   = market_cap / 1_000_000_000
        unit       = "bn USD"
        thr_disp   = 1.0

    return ConditionResult(
        passed=market_cap >= threshold,
        value=round(val_disp, 2),
        threshold=thr_disp,
        detail=f"시총 {val_disp:.2f}{unit} (기준 {thr_disp}{unit})",
    )


# ─────────────────────────────────────────────────
# Strategy 1 클래스
# ─────────────────────────────────────────────────

class Strategy1(BaseStrategy):
    """
    S1: 6-Factor 모멘텀 돌파 전략.

    6개 조건을 모두 충족하는 종목을 일일 선별.
    조건 충족 순서: C1→C2→C3→C5→C6 (빠른 필터) → C4 (ATH, 2차 필터).
    """

    STRATEGY_ID   = "S1"
    STRATEGY_NAME = "모멘텀 돌파 전략"
    DESCRIPTION   = (
        "① 60봉 저점 대비 +100% | ② 52주 최고 거래량 | ③ 20봉 상승 추세 | "
        "④ 신고가 근접(0%~-15%) | ⑤ 모멘텀 가속 | ⑥ 시총 ≥ 1조"
    )
    NEEDS_ATH      = True    # C4 조건에 ATH 필요
    MARKET         = "KR"    # 국내 전용 (US도 동일 로직 적용 가능)
    MIN_DATA_BARS  = 62      # C5 조건이 최소 62봉 요구

    # 조건 가중치 (향후 복합 스코어 계산에 활용 가능)
    CONDITION_LABELS = {
        "C1": "60봉 저점 대비 +100%↑",
        "C2": "52주 최고 거래량 달성",
        "C3": "20봉 상승 추세",
        "C4": "신고가 근접(0%~-15%)",
        "C5": "모멘텀 가속",
        "C6": "시총 ≥ 1조",
    }

    def screen(
        self,
        ticker: str,
        name: str,
        market: str,
        df: pd.DataFrame,
        market_cap: float,
        ath: float = 0.0,
    ) -> StrategyResult:
        """
        6개 조건 적용, StrategyResult 반환.

        ATH(ath)가 0이면 C4 조건 자동 실패.
        multi_screener.py의 2-pass 최적화에서 ATH는 C1~C3, C5, C6 통과 후에만 요청됨.
        """
        close_col = "Close" if "Close" in df.columns else (
            df.columns[3] if len(df.columns) > 3 else df.columns[-1]
        )
        close = float(df[close_col].iloc[-1]) if not df.empty else 0.0

        conditions: dict[str, ConditionResult] = {
            "C1": c1_low_breakout(df),
            "C2": c2_volume_explosion(df),
            "C3": c3_price_trend(df),
            "C4": c4_ath_proximity(close, ath),
            "C5": c5_momentum_acceleration(df),
            "C6": c6_market_cap_filter(market_cap, market),
        }

        return StrategyResult(
            ticker=ticker,
            name=name,
            market=market,
            strategy_id=self.STRATEGY_ID,
            strategy_name=self.STRATEGY_NAME,
            close=close,
            market_cap=market_cap,
            conditions=conditions,
        )

    def screen_without_ath(
        self,
        ticker: str,
        name: str,
        market: str,
        df: pd.DataFrame,
        market_cap: float,
    ) -> StrategyResult:
        """
        C4(ATH) 제외 5개 조건만 먼저 계산 — 2-pass 최적화 1차 패스용.
        ATH 조회 비용을 줄이기 위해 1차 통과 종목만 ATH를 수집한다.
        """
        close_col = "Close" if "Close" in df.columns else (
            df.columns[3] if len(df.columns) > 3 else df.columns[-1]
        )
        close = float(df[close_col].iloc[-1]) if not df.empty else 0.0

        conditions: dict[str, ConditionResult] = {
            "C1": c1_low_breakout(df),
            "C2": c2_volume_explosion(df),
            "C3": c3_price_trend(df),
            "C5": c5_momentum_acceleration(df),
            "C6": c6_market_cap_filter(market_cap, market),
        }

        return StrategyResult(
            ticker=ticker,
            name=name,
            market=market,
            strategy_id=self.STRATEGY_ID,
            strategy_name=self.STRATEGY_NAME,
            close=close,
            market_cap=market_cap,
            conditions=conditions,
        )

    def apply_ath(self, result: StrategyResult, ath: float) -> StrategyResult:
        """
        기존 StrategyResult에 C4 결과를 추가하고 passed 재계산.
        2-pass 최적화 2차 패스에서 호출.
        """
        result.conditions["C4"] = c4_ath_proximity(result.close, ath)
        result.passed_count     = sum(1 for c in result.conditions.values() if c.passed)
        result.total_conditions = len(result.conditions)
        result.passed = (result.passed_count == result.total_conditions)
        return result
