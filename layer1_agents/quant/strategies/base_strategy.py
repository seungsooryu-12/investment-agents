"""
layer1_agents/quant/strategies/base_strategy.py
퀀트 전략 추상 기반 클래스 + 공통 결과 타입.

새 전략 추가 방법
-----------------
1. strategies/strategy_N.py 파일 생성
2. BaseStrategy 상속
3. STRATEGY_ID, STRATEGY_NAME, DESCRIPTION, NEEDS_ATH, MARKET 지정
4. screen() 메서드 구현
5. strategies/__init__.py + multi_screener.py ACTIVE_STRATEGIES 등록
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd


# ─────────────────────────────────────────────────
# 공통 결과 타입
# ─────────────────────────────────────────────────

@dataclass
class ConditionResult:
    """개별 조건 평가 결과."""
    passed: bool
    value: Optional[float]       # 실제 계산값
    threshold: Optional[float]   # 기준값
    detail: str                  # 사람이 읽을 수 있는 설명


@dataclass
class StrategyResult:
    """단일 종목 × 단일 전략 스크리닝 결과."""
    ticker: str
    name: str
    market: str                             # "KR" | "US"
    strategy_id: str                        # "S1", "S2", ...
    strategy_name: str                      # "모멘텀 돌파 전략"
    close: float
    market_cap: float
    passed: bool = False
    passed_count: int = 0
    total_conditions: int = 0
    conditions: dict[str, ConditionResult] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.passed_count     = sum(1 for c in self.conditions.values() if c.passed)
        self.total_conditions = len(self.conditions)
        self.passed = (
            self.total_conditions > 0
            and self.passed_count == self.total_conditions
        )

    # ── 출력 헬퍼 ──────────────────────────────────

    def condition_emoji_line(self) -> str:
        """
        조건별 값/이모지 한 줄 요약.
        예: ①+112%  ②✅  ③✅  ④-3.2%  ⑤✅  ⑥✅
        """
        circled = ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨", "⑩"]
        parts: list[str] = []

        for i, (_, cond) in enumerate(sorted(self.conditions.items())):
            sym = circled[i] if i < len(circled) else f"({i+1})"
            if cond.value is not None and isinstance(cond.value, float):
                # 퍼센트 계열은 ±XX.X% 형식, 시총 등 큰 수는 ✅/❌
                if abs(cond.value) < 10_000:
                    parts.append(f"{sym}{cond.value:+.1f}%")
                else:
                    parts.append(f"{sym}{'✅' if cond.passed else '❌'}")
            else:
                parts.append(f"{sym}{'✅' if cond.passed else '❌'}")

        return "  ".join(parts)

    def market_cap_str(self) -> str:
        if self.market == "KR":
            t = self.market_cap / 1_000_000_000_000
            return f"{t:.1f}조"
        else:
            b = self.market_cap / 1_000_000_000
            return f"${b:.1f}B"

    def price_str(self) -> str:
        if self.market == "KR":
            return f"₩{self.close:,.0f}"
        return f"${self.close:,.2f}"


# ─────────────────────────────────────────────────
# 추상 기반 클래스
# ─────────────────────────────────────────────────

class BaseStrategy(ABC):
    """
    퀀트 스크리닝 전략 추상 기반 클래스.

    하위 클래스는 아래 클래스 변수와 screen() 메서드만 구현하면 된다.
    """

    # ── 필수 클래스 변수 (하위에서 반드시 재정의) ──
    STRATEGY_ID: str   = ""    # e.g. "S1"
    STRATEGY_NAME: str = ""    # e.g. "모멘텀 돌파 전략"
    DESCRIPTION: str   = ""    # 전략 간략 설명 (한 줄)

    # ── 선택적 클래스 변수 ──
    NEEDS_ATH: bool    = False  # 역대 신고가(All-Time High) 데이터 필요 여부
    MARKET: str        = "KR"   # 적용 시장: "KR" | "US" | "BOTH"
    MIN_DATA_BARS: int = 62     # 스크리닝에 필요한 최소 봉 수

    # ── 추상 메서드 ──────────────────────────────

    @abstractmethod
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
        단일 종목 스크리닝.

        Args:
            ticker     : 종목 코드 (e.g. "005930")
            name       : 종목명   (e.g. "삼성전자")
            market     : "KR" | "US"
            df         : OHLCV DataFrame (날짜 오름차순 인덱스)
                         컬럼: Open, High, Low, Close, Volume
            market_cap : 시가총액 (KR=원, US=USD)
            ath        : 역대 최고가 (NEEDS_ATH=True 인 경우에만 의미 있음;
                         0.0 이면 데이터 없음으로 C4 패스 실패)

        Returns:
            StrategyResult
        """
        ...

    # ── 공통 편의 메서드 ────────────────────────

    def __repr__(self) -> str:
        return f"<Strategy id={self.STRATEGY_ID!r} name={self.STRATEGY_NAME!r}>"

    @property
    def label(self) -> str:
        """출력용 레이블 (e.g. '[S1] 모멘텀 돌파 전략')."""
        return f"[{self.STRATEGY_ID}] {self.STRATEGY_NAME}"
