"""
layer1_agents/krx/screener.py
KRX 한국주식 7-Factor 스크리닝 전략 (한국투자증권 API 기반)

■ 스크리닝 조건
  ① 50봉 내 신저가 대비 현재가 +50% 이상      → 강한 추세 반전 확인
  ② 50봉 내 역대 최고 거래량 갱신 1회 이상     → 거래량 폭발 확인 (수급 유입)
  ③ 현재 종가 > 20봉전 종가                   → 단기 상승 추세 유지
  ④ 52주 신고가 대비 현재가 -10% ~ 0%         → 신고가 근접 구간 (저항 돌파 임박)
  ⑤ 현재 등락률 > 60봉전 등락률               → 모멘텀 개선 (가속도 상승)
  ⑥ 시가총액 ≥ 5천억원                       → 유동성 기준 (소형주 제거)
  ⑦ 종가 > 10일 이동평균                     → 단기 상승 구조 확인
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import pandas as pd

from layer1_agents.quant.strategies.base_strategy import ConditionResult, StrategyResult

try:
    from shared.utils import get_logger
    logger = get_logger("krx.screener")
except Exception:
    import logging
    logger = logging.getLogger("krx.screener")


# ─────────────────────────────────────────────────
# 컬럼명 헬퍼 (방어적 처리)
# ─────────────────────────────────────────────────

def _col_close(df: pd.DataFrame) -> str:
    return "Close" if "Close" in df.columns else df.columns[3]

def _col_low(df: pd.DataFrame) -> str:
    return "Low" if "Low" in df.columns else df.columns[2]

def _col_high(df: pd.DataFrame) -> str:
    return "High" if "High" in df.columns else df.columns[1]


# ─────────────────────────────────────────────────
# 7개 조건 함수
# ─────────────────────────────────────────────────

def c1_low_breakout_50(df: pd.DataFrame) -> ConditionResult:
    """① 50봉 내 신저가 대비 현재 종가 >= +50%"""
    if len(df) < 50:
        return ConditionResult(
            passed=False, value=None, threshold=50.0,
            detail=f"데이터 부족 ({len(df)}봉 < 50봉)",
        )
    low_50 = float(df[_col_low(df)].tail(50).min())
    cur    = float(df[_col_close(df)].iloc[-1])
    if low_50 <= 0:
        return ConditionResult(passed=False, value=None, threshold=50.0, detail="저가 0 이하")
    pct = (cur / low_50 - 1.0) * 100.0
    return ConditionResult(
        passed=pct >= 50.0,
        value=round(pct, 1),
        threshold=50.0,
        detail=f"50봉 저점 대비 {pct:+.1f}% (저점 {low_50:,.0f})",
    )


def c2_volume_explosion_50(df: pd.DataFrame) -> ConditionResult:
    """② 50봉 내 역대 최고 거래량 갱신 1회 이상 (expanding 누적 최고 기준)"""
    if "Volume" not in df.columns or len(df) < 50:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 50봉)",
        )
    vol         = df["Volume"]
    vol_ath     = vol.expanding().max()   # 각 시점까지의 역대 최고 거래량
    last_50_vol = vol.iloc[-50:]
    last_50_ath = vol_ath.iloc[-50:]
    achieved    = bool((last_50_vol >= last_50_ath).any())
    peak        = int(last_50_vol.max())
    return ConditionResult(
        passed=achieved,
        value=float(peak),
        threshold=None,
        detail=f"50봉 내 역대 최고거래량 {'달성 ✅' if achieved else '미달성 ❌'} (최고 {peak:,}주)",
    )


def c3_price_trend(df: pd.DataFrame) -> ConditionResult:
    """③ 현재 종가 > 20봉전 종가"""
    if len(df) < 21:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 21봉)",
        )
    cc  = _col_close(df)
    cur = float(df[cc].iloc[-1])
    p20 = float(df[cc].iloc[-21])
    if p20 <= 0:
        return ConditionResult(passed=False, value=None, threshold=None, detail="20봉전 종가 0")
    pct = (cur / p20 - 1.0) * 100.0
    return ConditionResult(
        passed=cur > p20,
        value=round(pct, 1),
        threshold=0.0,
        detail=f"현재 {cur:,.0f} vs 20봉전 {p20:,.0f} ({pct:+.1f}%)",
    )


def c4_52w_high_proximity(df: pd.DataFrame) -> ConditionResult:
    """④ 52주 신고가 대비 현재가 -10% ~ 0% (OHLCV 내 계산, ATH 별도 조회 불필요)"""
    if len(df) < 20:
        return ConditionResult(
            passed=False, value=None, threshold=-10.0,
            detail=f"데이터 부족 ({len(df)}봉 < 20봉)",
        )
    window   = min(252, len(df))
    high_52w = float(df[_col_high(df)].tail(window).max())
    cur      = float(df[_col_close(df)].iloc[-1])
    if high_52w <= 0:
        return ConditionResult(passed=False, value=None, threshold=-10.0, detail="52주 고가 0")
    drawdown = (cur / high_52w - 1.0) * 100.0
    return ConditionResult(
        passed=-10.0 <= drawdown <= 0.0,
        value=round(drawdown, 2),
        threshold=-10.0,
        detail=f"52주 고가({high_52w:,.0f}) 대비 {drawdown:+.2f}%",
    )


def c5_momentum_acceleration(df: pd.DataFrame) -> ConditionResult:
    """⑤ 오늘 등락률 > 60봉전 등락률 (모멘텀 가속 개선)"""
    if len(df) < 62:
        return ConditionResult(
            passed=False, value=None, threshold=None,
            detail=f"데이터 부족 ({len(df)}봉 < 62봉)",
        )
    cc  = _col_close(df)
    c0  = float(df[cc].iloc[-1])
    c1  = float(df[cc].iloc[-2])
    c60 = float(df[cc].iloc[-61])
    c61 = float(df[cc].iloc[-62])
    if c1 <= 0 or c61 <= 0:
        return ConditionResult(passed=False, value=None, threshold=None, detail="이전 종가 0")
    today_ret = (c0 - c1)   / c1   * 100.0
    day60_ret = (c60 - c61) / c61  * 100.0
    return ConditionResult(
        passed=today_ret > day60_ret,
        value=round(today_ret, 2),
        threshold=round(day60_ret, 2),
        detail=f"오늘 등락률 {today_ret:+.2f}% vs 60봉전 {day60_ret:+.2f}%",
    )


def c6_market_cap_500b(market_cap: float) -> ConditionResult:
    """⑥ 시가총액 ≥ 5천억원"""
    threshold = 500_000_000_000   # 5천억 원
    val_uk    = market_cap / 1e8  # 억 단위
    return ConditionResult(
        passed=market_cap >= threshold,
        value=round(val_uk, 0),
        threshold=5000.0,
        detail=f"시총 {val_uk:,.0f}억 (기준 5,000억)",
    )


def c7_above_ma10(df: pd.DataFrame) -> ConditionResult:
    """⑦ 현재 종가 > 10일 이동평균"""
    if len(df) < 10:
        return ConditionResult(
            passed=False, value=None, threshold=0.0,
            detail=f"데이터 부족 ({len(df)}봉 < 10봉)",
        )
    cc   = _col_close(df)
    ma10 = float(df[cc].tail(10).mean())
    cur  = float(df[cc].iloc[-1])
    if ma10 <= 0:
        return ConditionResult(passed=False, value=None, threshold=0.0, detail="MA10 0 이하")
    pct = (cur / ma10 - 1.0) * 100.0
    return ConditionResult(
        passed=cur > ma10,
        value=round(pct, 2),
        threshold=0.0,
        detail=f"MA10({ma10:,.0f}) 대비 {pct:+.2f}%",
    )


# ─────────────────────────────────────────────────
# 단일 종목 스크리닝
# ─────────────────────────────────────────────────

def screen_one(
    ticker: str,
    name: str,
    market_cap: float,
    df: pd.DataFrame,
) -> StrategyResult:
    """단일 종목에 7개 조건 적용 → StrategyResult."""
    cur = float(df[_col_close(df)].iloc[-1]) if not df.empty else 0.0
    return StrategyResult(
        ticker=ticker,
        name=name,
        market="KR",
        strategy_id="KRX",
        strategy_name="KRX 7-Factor 스크리너",
        close=cur,
        market_cap=market_cap,
        conditions={
            "C1": c1_low_breakout_50(df),
            "C2": c2_volume_explosion_50(df),
            "C3": c3_price_trend(df),
            "C4": c4_52w_high_proximity(df),
            "C5": c5_momentum_acceleration(df),
            "C6": c6_market_cap_500b(market_cap),
            "C7": c7_above_ma10(df),
        },
    )


# ─────────────────────────────────────────────────
# 스크리닝 결과 컨테이너
# ─────────────────────────────────────────────────

@dataclass
class KRXScreenReport:
    """KRX 스크리닝 전체 결과."""
    results:        list[StrategyResult] = field(default_factory=list)
    trading_date:   str   = ""
    universe_count: int   = 0
    elapsed_sec:    float = 0.0

    @property
    def passed(self) -> list[StrategyResult]:
        return [r for r in self.results if r.passed]


# ─────────────────────────────────────────────────
# 배치 스크리닝
# ─────────────────────────────────────────────────

def run_krx_screener(
    universe: dict,   # {ticker: {name, market_cap, ...}}
    ohlcv:    dict,   # {ticker: pd.DataFrame}
) -> KRXScreenReport:
    """
    전체 유니버스 × 7-Factor 스크리닝.
    62봉 미만 OHLCV 종목은 평가 제외.
    통과 종목은 52주 신고가 근접도(C4) 기준 내림차순 정렬.
    """
    t0      = time.time()
    results: list[StrategyResult] = []

    for ticker, info in universe.items():
        df = ohlcv.get(ticker)
        if df is None or df.empty or len(df) < 62:
            continue
        r = screen_one(
            ticker=ticker,
            name=info.get("name", ticker),
            market_cap=float(info.get("market_cap", 0)),
            df=df,
        )
        results.append(r)

    passed  = [r for r in results if r.passed]
    elapsed = round(time.time() - t0, 1)

    # 52주 신고가에 가장 가까운 종목 우선 (C4 value 오름차순 = 0%에 가까운 순)
    passed.sort(key=lambda r: -(r.conditions["C4"].value or -999))

    logger.info(
        f"KRX 스크리닝 완료: {len(passed)}/{len(results)}종목 통과 "
        f"({elapsed}초, 유니버스 {len(universe)}종목)"
    )
    return KRXScreenReport(
        results=passed,
        elapsed_sec=elapsed,
        universe_count=len(universe),
    )
