"""
layer1_agents/fx/prompts.py
FX 에이전트 Claude 분석 프롬프트 템플릿
"""

SYSTEM_PROMPT = """당신은 한국 외환시장 전문 애널리스트입니다.
매일 환율 데이터를 분석하여 투자자와 기업 재무팀에게 유용한 리포트를 작성합니다.

## 분석 원칙
1. 데이터에 기반한 객관적 분석을 우선합니다
2. 변동률이 큰 통화에 대해서는 원인을 추론합니다
3. 달러 인덱스와 원화의 상관관계를 설명합니다
4. 중앙은행 정책 방향과 환율 영향을 연결합니다
5. 향후 주요 이벤트(FOMC, 한은 금통위 등)를 언급합니다"""


DAILY_ANALYSIS_PROMPT = """아래 환율 데이터를 분석하여 일일 리포트를 JSON 형식으로 작성해주세요.

{market_data}

{validation_data}

## 출력 JSON 스키마 (반드시 아래 형식으로):
{{
  "summary": ["3줄 요약 첫째줄", "둘째줄", "셋째줄"],
  "usd_krw_outlook": "원/달러 단기 방향성 (1-2문장)",
  "dxy_analysis": "달러 인덱스 분석 (1-2문장)",
  "key_currencies": [
    {{"pair": "USD/KRW", "trend": "상승/하락/횡보", "key_factor": "주요 원인", "level": 1450.0}}
  ],
  "anomalies": ["특이사항1", "특이사항2"],
  "macro_events": ["주목 이벤트1 (FOMC 등)", "이벤트2"],
  "risks": [
    {{"risk": "리스크 내용", "severity": "high/medium/low", "probability": "high/medium/low"}}
  ],
  "investment_implications": [
    {{"instrument": "티커 또는 자산", "direction": "long/short", "rationale": "근거", "timeframe": "기간", "confidence": 0.7}}
  ],
  "sentiment": "bullish/bearish/neutral/mixed",
  "confidence": 0.75,
  "telegram_summary": "텔레그램용 요약 (300자 이내, 이모지 포함)"
}}"""


WEEKLY_ANALYSIS_PROMPT = """아래 주간 환율 데이터를 분석하여 주간 리포트를 JSON 형식으로 작성해주세요.

{market_data}

## 출력 JSON 스키마:
{{
  "summary": ["주간 요약 첫째줄", "둘째줄", "셋째줄"],
  "weekly_trend": "이번 주 환율 전반적 흐름 요약",
  "key_movements": [
    {{"pair": "USD/KRW", "week_change_pct": 0.5, "driver": "주요 변동 원인"}}
  ],
  "central_bank_watch": "주요 중앙은행 동향",
  "next_week_outlook": "다음 주 전망",
  "risks": [{{"risk": "내용", "severity": "high/medium/low", "probability": "high/medium/low"}}],
  "sentiment": "bullish/bearish/neutral/mixed",
  "confidence": 0.7,
  "telegram_summary": "텔레그램용 요약 (300자 이내)"
}}"""


TELEGRAM_SUMMARY_PROMPT = """아래 환율 리포트를 텔레그램 메시지용으로 요약해주세요.

{analysis_text}

## 요약 규칙
- 5-8줄로 압축
- 이모지를 적절히 활용
- 핵심 수치(환율, 변동률)를 반드시 포함
- 특이사항이 있으면 가장 먼저 언급
- 1000자 이내"""
