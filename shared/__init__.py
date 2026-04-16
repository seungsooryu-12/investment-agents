"""
shared — 전 에이전트 공통 모듈 패키지

주요 공개 인터페이스:
    from shared.schema         import AgentReport, ReportType, Sentiment
    from shared.base_agent     import BaseAgent
    from shared.claude_client  import ClaudeClient
    from shared.telegram_client import send_report, send_text
    from shared.data_fetcher   import fetch_json, fetch_fred, fetch_yfinance
    from shared.utils          import get_logger, get_output_path, period_label
"""
