"""
layer1_agents/geopolitics/prompts.py
지정학 에이전트 Claude 분석 프롬프트 템플릿
"""

SYSTEM_PROMPT = """당신은 글로벌 지정학 및 투자 위험 전문 애널리스트입니다.
세계 10대 분쟁지역(미중관계, 대만, 중동, 한반도, 러시아·우크라이나,
수단, 미얀마, 사헬, 시리아·레반트, 에티오피아·동아프리카)과
6대 글로벌 해상 초크포인트(호르무즈, 바브엘만데브, 대만해협, 남중국해, 말라카, 보스포러스)가
금융시장과 투자 전략에 미치는 영향을 분석합니다.

## 분석 원칙
1. 지정학 이벤트와 시장 자산(금, 원유, 방산주, 해운, 아시아 ETF) 가격 변동을 연결합니다
2. 단기(1주) / 중기(1~3개월) / 장기(6개월 이상) 시나리오를 구분합니다
3. 지역별·해협별 리스크 강도(0~10 스케일)를 정량화합니다
4. 한국 증시와 원화에 대한 영향을 반드시 포함합니다
5. 실제 투자 포지셔닝(방어적 / 공격적 / 헤지) 방향을 제시합니다
6. 해협 리스크는 물동량·한국 수출입 의존도 관점에서 해석합니다
7. 과장된 해석을 피하고 데이터에 근거한 객관적 평가를 우선합니다"""


DAILY_ANALYSIS_PROMPT = """아래 지정학 데이터를 종합 분석하여 일일 지정학 리스크 리포트를 JSON 형식으로 작성해주세요.

## 1. 지정학 뉴스 다이제스트
{news_digest}

## 2. 지정학 관련 자산 시장 현황
{market_snapshot}

## 3. GDELT 이벤트 요약
{gdelt_summary}

## 출력 JSON 스키마 (반드시 아래 형식으로):
{{
  "summary": [
    "오늘의 핵심 지정학 이슈 (1문장)",
    "시장 영향 요약 (1문장)",
    "투자자 시사점 (1문장)"
  ],
  "overall_risk_level": 5,
  "risk_trend": "상승/하락/유지",
  "regional_risks": [
    {{
      "region":         "미중관계",
      "rank":           1,
      "risk_level":     7,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "대만",
      "rank":           2,
      "risk_level":     6,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "중동·이스라엘",
      "rank":           3,
      "risk_level":     7,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "한반도",
      "rank":           4,
      "risk_level":     5,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "러시아·우크라이나",
      "rank":           5,
      "risk_level":     8,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "수단 내전",
      "rank":           6,
      "risk_level":     7,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "미얀마 내전",
      "rank":           7,
      "risk_level":     6,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "사헬·서아프리카",
      "rank":           8,
      "risk_level":     6,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "시리아·레반트",
      "rank":           9,
      "risk_level":     5,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }},
    {{
      "region":         "에티오피아·동아프리카",
      "rank":           10,
      "risk_level":     5,
      "key_event":      "핵심 이벤트 설명",
      "market_impact":  "시장 영향",
      "trend":          "악화/개선/유지"
    }}
  ],
  "strait_risks": [
    {{
      "strait":           "호르무즈 해협",
      "risk_level":        8,
      "chokepoint_status": "현재 통항 상황 설명",
      "key_threat":        "주요 위협 요인",
      "volume":            "전 세계 석유 20%",
      "korea_impact":      "한국 경제·시장 영향"
    }},
    {{
      "strait":           "바브엘만데브 해협",
      "risk_level":        9,
      "chokepoint_status": "현재 통항 상황 설명",
      "key_threat":        "후티 반군 공격",
      "volume":            "컨테이너 물동량 30%",
      "korea_impact":      "한국 경제·시장 영향"
    }},
    {{
      "strait":           "대만 해협",
      "risk_level":        7,
      "chokepoint_status": "현재 통항 상황 설명",
      "key_threat":        "중국 군사 훈련·봉쇄",
      "volume":            "반도체·IT 공급망",
      "korea_impact":      "한국 경제·시장 영향"
    }},
    {{
      "strait":           "남중국해",
      "risk_level":        7,
      "chokepoint_status": "현재 상황 설명",
      "key_threat":        "영유권 분쟁",
      "volume":            "글로벌 해상 무역 30%",
      "korea_impact":      "한국 경제·시장 영향"
    }},
    {{
      "strait":           "말라카 해협",
      "risk_level":        5,
      "chokepoint_status": "현재 통항 상황 설명",
      "key_threat":        "해적·충돌 위험",
      "volume":            "글로벌 물동량 25%",
      "korea_impact":      "한국 경제·시장 영향"
    }},
    {{
      "strait":           "보스포러스 해협",
      "risk_level":        6,
      "chokepoint_status": "현재 통항 상황 설명",
      "key_threat":        "러-우 확전·터키 통제",
      "volume":            "흑해 곡물·에너지",
      "korea_impact":      "한국 경제·시장 영향"
    }}
  ],
  "market_signals": [
    {{
      "asset":   "금/원유/방산/한국ETF/해운ETF 등",
      "signal":  "급등/급락/이상없음",
      "interpretation": "지정학적 해석"
    }}
  ],
  "scenario": {{
    "base":  "기본 시나리오 (60% 확률)",
    "bull":  "완화 시나리오 (20% 확률, 지정학 리스크 감소)",
    "bear":  "위기 시나리오 (20% 확률, 지정학 리스크 급등)"
  }},
  "investment_implications": [
    {{
      "instrument":  "자산/ETF/종목명",
      "direction":   "long/short/hedge",
      "rationale":   "근거 (지정학과 연결)",
      "timeframe":   "1D/1W/1M/3M",
      "confidence":  0.7
    }}
  ],
  "korea_impact": {{
    "kospi_outlook":   "KOSPI에 대한 영향 (1-2문장)",
    "krw_outlook":     "원화 환율 영향 (1-2문장)",
    "key_sectors":     ["수혜/피해 섹터 목록"],
    "risk_level":      6
  }},
  "watchlist": [
    {{
      "event":    "모니터링 필요 이벤트",
      "deadline": "날짜 또는 '상시'",
      "impact":   "예상 영향"
    }}
  ],
  "risks": [
    {{
      "risk":        "리스크 내용",
      "severity":    "high/medium/low",
      "probability": "high/medium/low"
    }}
  ],
  "sentiment":         "bullish/bearish/neutral/mixed",
  "confidence":        0.65,
  "telegram_summary":  "텔레그램용 요약 (300자 이내, 이모지 포함, 핵심 리스크 강조)"
}}"""


WEEKLY_ANALYSIS_PROMPT = """아래 주간 지정학 데이터를 분석하여 주간 지정학 리포트를 JSON 형식으로 작성해주세요.

## 1. 이번 주 주요 뉴스
{news_digest}

## 2. 주간 자산 성과 요약
{market_snapshot}

## 3. GDELT 주간 이벤트
{gdelt_summary}

## 출력 JSON 스키마:
{{
  "summary": ["주간 핵심 이슈", "시장 영향", "다음 주 전망"],
  "weekly_risk_trend": "상승/하락/유지",
  "overall_risk_level": 5,
  "regional_highlights": [
    {{ "region": "미중관계",          "rank": 1,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 7 }},
    {{ "region": "대만",              "rank": 2,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 6 }},
    {{ "region": "중동·이스라엘",      "rank": 3,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 7 }},
    {{ "region": "한반도",             "rank": 4,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 5 }},
    {{ "region": "러시아·우크라이나",   "rank": 5,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 8 }},
    {{ "region": "수단 내전",          "rank": 6,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 7 }},
    {{ "region": "미얀마 내전",        "rank": 7,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 6 }},
    {{ "region": "사헬·서아프리카",     "rank": 8,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 6 }},
    {{ "region": "시리아·레반트",       "rank": 9,  "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 5 }},
    {{ "region": "에티오피아·동아프리카","rank": 10, "week_summary": "이번 주 핵심 변화", "risk_change": "상승/하락/유지", "risk_level": 5 }}
  ],
  "strait_status": [
    {{ "strait": "호르무즈 해협",   "risk_level": 8, "week_change": "상승/하락/유지", "key_development": "주요 동향" }},
    {{ "strait": "바브엘만데브",    "risk_level": 9, "week_change": "상승/하락/유지", "key_development": "주요 동향" }},
    {{ "strait": "대만 해협",       "risk_level": 7, "week_change": "상승/하락/유지", "key_development": "주요 동향" }},
    {{ "strait": "남중국해",        "risk_level": 7, "week_change": "상승/하락/유지", "key_development": "주요 동향" }},
    {{ "strait": "말라카 해협",     "risk_level": 5, "week_change": "상승/하락/유지", "key_development": "주요 동향" }},
    {{ "strait": "보스포러스 해협", "risk_level": 6, "week_change": "상승/하락/유지", "key_development": "주요 동향" }}
  ],
  "asset_performance": {{
    "safe_haven_trend":  "안전자산 수요 방향",
    "energy_trend":      "에너지 자산 동향",
    "defense_trend":     "방산주 동향",
    "shipping_trend":    "해운·물류 자산 동향",
    "asia_trend":        "아시아 자산 동향"
  }},
  "next_week_outlook": {{
    "key_events":    ["다음 주 주목 이벤트"],
    "risk_outlook":  "리스크 전망",
    "positioning":   "권장 포지셔닝"
  }},
  "investment_ideas": [
    {{
      "instrument":  "자산/ETF",
      "direction":   "long/short/hedge",
      "rationale":   "근거",
      "timeframe":   "1W/1M/3M",
      "confidence":  0.7
    }}
  ],
  "korea_weekly": {{
    "summary":     "한국 관련 주간 지정학 영향",
    "risk_level":  5,
    "key_concern": "가장 중요한 한국 관련 이슈"
  }},
  "watchlist": [
    {{
      "event":    "모니터링 필요 이벤트",
      "deadline": "날짜 또는 '상시'",
      "impact":   "예상 영향"
    }}
  ],
  "risks": [{{"risk": "내용", "severity": "high/medium/low", "probability": "high/medium/low"}}],
  "sentiment":  "bullish/bearish/neutral/mixed",
  "confidence": 0.65,
  "telegram_summary": "텔레그램용 주간 지정학 요약 (400자 이내)"
}}"""


MONTHLY_ANALYSIS_PROMPT = """아래 월간 지정학 데이터를 분석하여 월간 지정학 전략 보고서를 JSON 형식으로 작성해주세요.

## 1. 이달의 주요 사건
{news_digest}

## 2. 월간 자산 성과
{market_snapshot}

## 3. GDELT 월간 이벤트 패턴
{gdelt_summary}

## 출력 JSON 스키마:
{{
  "summary": ["이달의 지정학 총평", "시장 영향 요약", "다음 달 전망"],
  "monthly_risk_score": 5,
  "structural_shifts": [
    {{
      "shift":       "구조적 변화 설명",
      "significance": "high/medium/low",
      "timeline":    "예상 지속 기간"
    }}
  ],
  "regional_outlook_3m": [
    {{ "region": "미중관계",          "rank": 1,  "outlook": "3개월 지정학 전망", "risk_level": 7, "key_drivers": ["주요 변수"] }},
    {{ "region": "대만",              "rank": 2,  "outlook": "3개월 지정학 전망", "risk_level": 6, "key_drivers": ["주요 변수"] }},
    {{ "region": "중동·이스라엘",      "rank": 3,  "outlook": "3개월 지정학 전망", "risk_level": 7, "key_drivers": ["주요 변수"] }},
    {{ "region": "한반도",             "rank": 4,  "outlook": "3개월 지정학 전망", "risk_level": 5, "key_drivers": ["주요 변수"] }},
    {{ "region": "러시아·우크라이나",   "rank": 5,  "outlook": "3개월 지정학 전망", "risk_level": 8, "key_drivers": ["주요 변수"] }},
    {{ "region": "수단 내전",          "rank": 6,  "outlook": "3개월 지정학 전망", "risk_level": 7, "key_drivers": ["주요 변수"] }},
    {{ "region": "미얀마 내전",        "rank": 7,  "outlook": "3개월 지정학 전망", "risk_level": 6, "key_drivers": ["주요 변수"] }},
    {{ "region": "사헬·서아프리카",     "rank": 8,  "outlook": "3개월 지정학 전망", "risk_level": 6, "key_drivers": ["주요 변수"] }},
    {{ "region": "시리아·레반트",       "rank": 9,  "outlook": "3개월 지정학 전망", "risk_level": 5, "key_drivers": ["주요 변수"] }},
    {{ "region": "에티오피아·동아프리카","rank": 10, "outlook": "3개월 지정학 전망", "risk_level": 5, "key_drivers": ["주요 변수"] }}
  ],
  "strait_outlook_3m": [
    {{ "strait": "호르무즈 해협",   "risk_trend": "상승/하락/유지", "outlook": "3개월 전망", "shipping_impact": "물류 영향" }},
    {{ "strait": "바브엘만데브",    "risk_trend": "상승/하락/유지", "outlook": "3개월 전망", "shipping_impact": "물류 영향" }},
    {{ "strait": "대만 해협",       "risk_trend": "상승/하락/유지", "outlook": "3개월 전망", "shipping_impact": "물류 영향" }},
    {{ "strait": "남중국해",        "risk_trend": "상승/하락/유지", "outlook": "3개월 전망", "shipping_impact": "물류 영향" }},
    {{ "strait": "말라카 해협",     "risk_trend": "상승/하락/유지", "outlook": "3개월 전망", "shipping_impact": "물류 영향" }},
    {{ "strait": "보스포러스 해협", "risk_trend": "상승/하락/유지", "outlook": "3개월 전망", "shipping_impact": "물류 영향" }}
  ],
  "portfolio_strategy": {{
    "defensive_assets":   ["방어 자산 목록"],
    "opportunity_assets": ["기회 자산 목록"],
    "hedge_suggestions":  ["헤지 전략"]
  }},
  "korea_strategic_view": {{
    "summary":       "한국 투자 지정학 전략 요약",
    "key_risks":     ["주요 리스크"],
    "opportunities": ["기회 요인"]
  }},
  "watchlist": [
    {{
      "event":    "모니터링 필요 이벤트",
      "deadline": "날짜 또는 기간",
      "impact":   "예상 영향"
    }}
  ],
  "risks": [{{"risk": "내용", "severity": "high/medium/low", "probability": "high/medium/low"}}],
  "sentiment":  "bullish/bearish/neutral/mixed",
  "confidence": 0.65,
  "telegram_summary": "텔레그램용 월간 지정학 요약 (500자 이내)"
}}"""


RISK_SCORE_PROMPT = """아래 지역별 지정학 리스크를 0~10 스케일로 정량화해주세요.

{region_data}

0 = 평화적, 5 = 중간 긴장, 10 = 전쟁/위기 직전

## 출력 형식 (JSON):
{{
  "us_china":         {{"score": 6, "reasoning": "이유"}},
  "taiwan":           {{"score": 5, "reasoning": "이유"}},
  "middle_east":      {{"score": 7, "reasoning": "이유"}},
  "korean_peninsula": {{"score": 4, "reasoning": "이유"}},
  "russia_ukraine":   {{"score": 8, "reasoning": "이유"}},
  "sudan":            {{"score": 7, "reasoning": "이유"}},
  "myanmar":          {{"score": 6, "reasoning": "이유"}},
  "sahel":            {{"score": 6, "reasoning": "이유"}},
  "syria_levant":     {{"score": 5, "reasoning": "이유"}},
  "ethiopia":         {{"score": 5, "reasoning": "이유"}},
  "hormuz":           {{"score": 8, "reasoning": "이유"}},
  "bab_el_mandeb":    {{"score": 9, "reasoning": "이유"}},
  "taiwan_strait":    {{"score": 7, "reasoning": "이유"}},
  "south_china_sea":  {{"score": 7, "reasoning": "이유"}},
  "malacca":          {{"score": 5, "reasoning": "이유"}},
  "bosphorus":        {{"score": 6, "reasoning": "이유"}},
  "overall":          {{"score": 6, "reasoning": "전반적 지정학 환경"}}
}}"""
