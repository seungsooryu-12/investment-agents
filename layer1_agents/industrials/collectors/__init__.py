"""layer1_agents/industrials/collectors — 데이터 수집 모듈 (지연 임포트)"""

def __getattr__(name):
    if name == "IndustrialsYfinanceCollector":
        from layer1_agents.industrials.collectors.yfinance_collector import IndustrialsYfinanceCollector
        return IndustrialsYfinanceCollector
    if name == "IndustrialsNewsCollector":
        from layer1_agents.industrials.collectors.news_collector import IndustrialsNewsCollector
        return IndustrialsNewsCollector
    if name == "IndustrialsOrderCollector":
        from layer1_agents.industrials.collectors.order_collector import IndustrialsOrderCollector
        return IndustrialsOrderCollector
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "IndustrialsYfinanceCollector",
    "IndustrialsNewsCollector",
    "IndustrialsOrderCollector",
]
