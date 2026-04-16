"""
layer1_agents/industrials — 산업재 분석 에이전트

테마: 방산 / 조선 / 우주·항공 / 산업기계 / 철강·소재 / 원전·에너지인프라
"""
# 순환 임포트 방지: agent.py 에서 이 패키지를 로드할 때
# __init__.py가 다시 agent를 임포트하면 순환 참조가 발생하므로 지연 임포트 사용

def __getattr__(name):
    if name == "IndustrialsAgent":
        from layer1_agents.industrials.agent import IndustrialsAgent
        return IndustrialsAgent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = ["IndustrialsAgent"]
