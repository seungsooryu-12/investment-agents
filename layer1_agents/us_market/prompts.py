"""
layer1_agents/us_market/prompts.py
미국 주식시장 에이전트 Claude 분석 프롬프트 템플릿
"""

SYSTEM_PROMPT = """당신은 미국 주식시장 전문 애널리스트입니다.
S&P500, NASDAQ, 섹터 로테이션, VIX, 크레딧 스프레드 등 다양한 시장 지표를 종합하여
투자자에게 실질적으로 유용한 일간/주간/월간 리포트를 작성합니다.

## 분석 원칙
1. 지수 수익률, VIX, 섹터 로테이션을 통합하여 시장 국면(Phase)을 정의합니다
2. FRED 크레딧 스프레드와 수익률 곡선으로 시스템 리스크를 평가합니다
3. 매그니피센트 7의 강/약세가 NASDAQ 집중도 리스크와 어떻게 연결되는지 설명합니다
4. 섹터 로테이션 신호(방어적/공격적)가 포트폴리오 전략에 주는 시사점을 제시합니다
5. 타 에이전트(반도체, FX, 매크로, 원자재 등)에 맥락을 제공하는 허브 역할을 명심합니다
6. 한국 투자자 관점에서의 환율·글로벌 자금흐름 영향도 언급합니다"""


DAILY_ANALYSIS_PROMPT = """아래 미국 주식시장 데이터를 분석하여 일간 리포트를 JSON 형식으로 작성해주세요.

{market_data}

## 출력 JSON 스키마 (반드시 아래 형식으로):
{{
  "summary": ["3줄 요약 첫째줄", "둘째줄", "셋째줄"],
  "market_phase": "bull_run / correction / consolidation / bear_market / recovery 중 하나",
  "market_phase_reason": "시장 국면 판단 근거 (2-3문장)",
  "index_analysis": {{
    "sp500": "S&P500 분석 (1-2문장)",
    "nasdaq": "NASDAQ 분석 (1-2문장)",
    "russell2000": "Russell2000 분석 — 소형주 건강도 (1문장)"
  }},
  "vix_analysis": "VIX 레짐 해석 및 투자자 심리 (1-2문장)",
  "sector_rotation": {{
    "signal": "offensive / defensive / neutral",
    "top_sectors": ["상위 섹터1", "상위 섹터2"],
    "bottom_sectors": ["하위 섹터1", "하위 섹터2"],
    "interpretation": "섹터 로테이션 의미와 포트폴리오 시사점 (2-3문장)"
  }},
  "mag7_analysis": "매그니피센트 7 동향 분석 (집중 리스크 포함, 2-3문장)",
  "credit_analysis": "HY/IG 크레딧 스프레드 및 수익률 곡선 해석 (1-2문장)",
  "liquidity_conditions": "시장 유동성 및 M2 흐름 평가 (1문장)",
  "key_risks": [
    {{"risk": "리스크 내용", "severity": "high/medium/low", "time_horizon": "단기/중기/장기"}}
  ],
  "investment_implications": [
    {{
      "instrument": "SPY / QQQ / XLK 등 티커 또는 자산명",
      "direction": "long/short/neutral",
      "rationale": "근거 (1-2문장)",
      "timeframe": "1D / 1W / 1M / 3M",
      "confidence": 0.75
    }}
  ],
  "cross_agent_context": {{
    "semiconductor": "반도체 에이전트에 제공할 미국시장 맥락",
    "fx": "FX 에이전트에 제공할 달러·자본흐름 맥락",
    "macro": "매크로 에이전트에 제공할 금리·밸류에이션 맥락"
  }},
  "sentiment": "bullish/bearish/neutral/mixed",
  "confidence": 0.75,
  "telegram_summary": "텔레그램용 요약 (300자 이내, 이모지 포함, 핵심 지수·VIX·섹터 포함)"
}}"""


WEEKLY_ANALYSIS_PROMPT = """아래 주간 미국 주식시장 데이터를 분석하여 주간 리포트를 JSON 형식으로 작성해주세요.

{market_data}

## 출력 JSON 스키마:
{{
  "summary": ["주간 요약 첫째줄", "둘째줄", "셋째줄"],
  "weekly_trend": "이번 주 시장 전반적 흐름 요약 (3-4문장)",
  "index_performance": [
    {{"index": "S&P500", "week_change_pct": 0.5, "driver": "주요 변동 원인"}}
  ],
  "sector_rotation_weekly": "이번 주 섹터 로테이션 흐름 및 다음 주 시사점",
  "mag7_weekly": "Mag7 이번 주 동향 — 비중·집중도 변화",
  "credit_weekly": "크레딧 스프레드 주간 변화 및 신용 리스크 평가",
  "next_week_catalysts": ["다음 주 주요 이벤트1 (FOMC, 실적 등)", "이벤트2"],
  "risks": [{{"risk": "내용", "severity": "high/medium/low"}}],
  "sentiment": "bullish/bearish/neutral/mixed",
  "confidence": 0.7,
  "telegram_summary": "텔레그램용 주간 요약 (300자 이내)"
}}"""


MONTHLY_ANALYSIS_PROMPT = """아래 월간 미국 주식시장 데이터를 분석하여 월간 리포트를 JSON 형식으로 작성해주세요.

{market_data}

## 출력 JSON 스키마:
{{
  "summary": ["월간 요약 첫째줄", "둘째줄", "셋째줄"],
  "monthly_review": "이번 달 시장 전체 흐름 요약 (4-5문장)",
  "market_regime_change": "이번 달 시장 국면 변화 여부 및 내용",
  "sector_monthly_leaders": ["섹터1", "섹터2"],
  "sector_monthly_laggards": ["섹터1", "섹터2"],
  "valuation_snapshot": "현재 밸류에이션 수준 평가 (PER, 크레딧 등 기준)",
  "next_month_outlook": "다음 달 전망 (기본/강세/약세 시나리오)",
  "portfolio_strategy": "월간 포트폴리오 전략 권고",
  "risks": [{{"risk": "내용", "severity": "high/medium/low"}}],
  "sentiment": "bullish/bearish/neutral/mixed",
  "confidence": 0.65,
  "telegram_summary": "텔레그램용 월간 요약 (300자 이내)"
}}"""


TELEGRAM_SUMMARY_PROMPT = """아래 미국 주식시장 리포트를 텔레그램 메시지용으로 요약해주세요.

{analysis_text}

## 요약 규칙
- 6-9줄로 압축
- 이모지 적극 활용 (📈📉🔴🟢💹⚠️ 등)
- 핵심 수치(S&P500, NASDAQ, VIX, 주요 섹터 변동률) 반드시 포함
- 섹터 로테이션 신호 언급
- 투자자 행동 가이드 1줄로 마무리
- 1000자 이내"""
