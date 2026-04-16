"""
layer1_agents/quant/strategies/__init__.py

퀀트 스크리닝 전략 패키지.

새 전략 추가 방법
-----------------
1. strategies/strategy_N.py 파일 생성
2. BaseStrategy 상속, STRATEGY_ID / STRATEGY_NAME / DESCRIPTION 지정
3. screen() 메서드 구현
4. 이 파일의 __all__ 및 REGISTERED_STRATEGIES 에 추가
5. multi_screener.py 의 ACTIVE_STRATEGIES 에 Strategy_N() 인스턴스 추가

현재 등록된 전략
---------------
- S1: Strategy1 — 6-Factor 모멘텀 돌파 전략
"""

from layer1_agents.quant.strategies.base_strategy import (
    BaseStrategy,
    StrategyResult,
)
from layer1_agents.quant.strategies.strategy_1 import Strategy1

# 등록된 전략 목록 (순서 보존)
REGISTERED_STRATEGIES: list[type[BaseStrategy]] = [
    Strategy1,
    # Strategy2,   # ← 추가 예정
    # Strategy3,   # ← 추가 예정
]

__all__ = [
    "BaseStrategy",
    "StrategyResult",
    "Strategy1",
    "REGISTERED_STRATEGIES",
]
