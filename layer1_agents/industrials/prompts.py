"""
layer1_agents/industrials/prompts.py

산업재 에이전트 Claude 분석 프롬프트
— 방산 / 조선 / 우주항공 / 산업기계 / 철강 / 원전인프라 6개 테마 분석
"""

# ══════════════════════════════════════════════
# 시스템 프롬프트
# ══════════════════════════════════════════════

SYSTEM_PROMPT = """당신은 글로벌 산업재 섹터 전문 투자 분석가입니다.

담당 테마:
① 방산 — NATO 지출 확대, K-방산 수출, 무인기·유도무기 수요
② 조선 — LNG선 슈퍼사이클, 친환경 선박(이중연료·암모니아), 군함 수주
③ 우주·항공 — 상업 우주, SMR위성, 발사체 경쟁, 도심항공모빌리티(AAM)
④ 산업기계 — 건설장비 사이클, 산업자동화, 리쇼어링 설비투자
⑤ 철강·소재 — 인프라 수요, 그린스틸 전환, 수소환원제철
⑥ 원전·에너지인프라 — AI 전력 수요, SMR 원전 르네상스, 전력망 투자

분석 원칙:
- 트렌드 중심: 단순 수치보다 '왜 지금이 투자 기회인가'를 설명
- 한국 기업 비중: 글로벌 흐름이 한국 산업재에 미치는 영향 필수 분석
- 수주 사이클: 수주 → 착공 → 매출 인식 시차를 고려한 중장기 관점
- 리스크 명시: 각 투자 아이디어마다 핵심 리스크 1개 이상 제시
- 신뢰도: 데이터가 부족하면 confidence를 낮게 설정 (0.4 이하)

출력 형식: 반드시 JSON만 출력. 마크다운 코드블록 없이 순수 JSON."""


# ══════════════════════════════════════════════
# 일간 분석 프롬프트
# ══════════════════════════════════════════════

DAILY_ANALYSIS_PROMPT = """
=== 산업재 일간 분석 ({date}) ===

아래 데이터를 바탕으로 오늘의 산업재 섹터 투자 분석을 수행하세요.

--- 시장 데이터 ---
{market_snapshot}

--- 뉴스 다이제스트 ---
{news_digest}

--- 수주·지표 요약 ---
{order_summary}

---

다음 JSON 스키마로 정확히 응답하세요:

{{
  "summary": [
    "한 줄 요약 1 (오늘 가장 중요한 테마 변화)",
    "한 줄 요약 2 (주목 종목 또는 섹터)",
    "한 줄 요약 3 (투자자에게 전달할 핵심 메시지)"
  ],
  "sentiment": "bullish|bearish|neutral|mixed",
  "confidence": 0.0~1.0,

  "theme_analysis": {{
    "defense": {{
      "trend": "상승|하락|횡보|혼조",
      "signal": "방산 테마 핵심 시그널 1~2문장",
      "key_event": "오늘 가장 중요한 방산 이벤트 (없으면 null)",
      "korea_angle": "K-방산 수출·국내 방산주 관련 분석"
    }},
    "shipbuilding": {{
      "trend": "상승|하락|횡보|혼조",
      "signal": "조선 테마 핵심 시그널",
      "key_event": "주요 수주 발표 또는 시황 변화 (없으면 null)",
      "korea_angle": "국내 조선 3사(HD한국조선해양·삼성중공업·한화오션) 동향"
    }},
    "aerospace": {{
      "trend": "상승|하락|횡보|혼조",
      "signal": "우주·항공 테마 핵심 시그널",
      "key_event": "발사, 계약, 규제 변화 등 (없으면 null)",
      "korea_angle": "KAI·한화에어로스페이스·쎄트렉아이 등 국내 우주기업 동향"
    }},
    "machinery": {{
      "trend": "상승|하락|횡보|혼조",
      "signal": "산업기계 테마 핵심 시그널",
      "key_event": "CAT/Deere 실적, PMI, 수주 등 (없으면 null)",
      "korea_angle": "두산에너빌리티·HD현대인프라·두산밥캣 동향"
    }},
    "steel": {{
      "trend": "상승|하락|횡보|혼조",
      "signal": "철강 테마 핵심 시그널",
      "key_event": "철광석·원료탄 가격, 관세, 수요 변화 (없으면 null)",
      "korea_angle": "POSCO홀딩스·현대제철 동향"
    }},
    "nuclear_energy": {{
      "trend": "상승|하락|횡보|혼조",
      "signal": "원전·에너지인프라 핵심 시그널",
      "key_event": "원전 계약, SMR 승인, 우라늄 가격 등 (없으면 null)",
      "korea_angle": "두산에너빌리티·한전KPS·한전기술 동향"
    }}
  }},

  "key_signals": [
    {{
      "name": "시그널명",
      "value": "수치 또는 상태",
      "unit": "단위",
      "change": "+X% 또는 변화 설명",
      "significance": "high|medium|low",
      "description": "투자자 관점에서의 해석 1문장"
    }}
  ],

  "market_outlook": {{
    "base": "기본 시나리오 (가장 가능성 높은 경로, 2~3문장)",
    "bull": "강세 시나리오 (트리거 + 수혜 종목·테마)",
    "bear": "약세 시나리오 (리스크 요인 + 방어 전략)"
  }},

  "investment_ideas": [
    {{
      "ticker": "종목코드",
      "name": "종목명",
      "direction": "long|short|neutral",
      "rationale": "투자 근거 (트렌드·수주·실적 등 구체적 근거 2~3문장)",
      "time_horizon": "1D|1W|1M|3M|1Y",
      "theme": "defense|shipbuilding|aerospace|machinery|steel|nuclear_energy",
      "catalyst": "단기 촉매 이벤트",
      "target_price": null,
      "stop_loss": null
    }}
  ],

  "trending_themes": [
    {{
      "theme": "테마명",
      "momentum": "급등|상승|횡보|하락|급락",
      "reason": "모멘텀 배경 1문장",
      "investment_approach": "이 테마에 접근하는 구체적 투자 방법"
    }}
  ],

  "risks": [
    "리스크 1 (구체적, 산업재 섹터 특화)",
    "리스크 2",
    "리스크 3"
  ],

  "telegram_summary": "📊 산업재 {date}\\n\\n[핵심 테마 변화 1줄]\\n\\n🔺방산: [동향]\\n🚢조선: [동향]\\n🚀우주: [동향]\\n⚙️기계: [동향]\\n🏗️철강: [동향]\\n☢️원전: [동향]\\n\\n💡오늘의 주목 종목: [종목명] — [근거 1줄]"
}}
"""


# ══════════════════════════════════════════════
# 주간 분석 프롬프트
# ══════════════════════════════════════════════

WEEKLY_ANALYSIS_PROMPT = """
=== 산업재 주간 분석 ({week}) ===

이번 주 산업재 섹터의 트렌드·수주 흐름·투자 기회를 종합 분석하세요.

--- 주간 시장 데이터 ---
{market_snapshot}

--- 주간 뉴스 다이제스트 ---
{news_digest}

--- 수주·지표 요약 ---
{order_summary}

---

주간 분석은 단기 노이즈보다 **중기 트렌드와 수주 사이클**에 집중하세요.

다음 JSON 스키마로 응답하세요:

{{
  "summary": [
    "주간 핵심 변화 1 (이번 주 가장 큰 테마 이동)",
    "주간 핵심 변화 2 (수주·계약·규제 이슈)",
    "주간 핵심 변화 3 (다음 주 주목 이벤트)"
  ],
  "sentiment": "bullish|bearish|neutral|mixed",
  "confidence": 0.0~1.0,

  "weekly_theme_review": {{
    "defense": {{
      "weekly_performance": "이번 주 방산 섹터 등락 및 배경",
      "key_development": "이번 주 가장 중요한 방산 개발 사항",
      "order_flow": "알려진 수주·계약 동향",
      "outlook_next_week": "다음 주 방산 섹터 주목 이벤트·예상 방향"
    }},
    "shipbuilding": {{
      "weekly_performance": "이번 주 조선 섹터 등락",
      "key_development": "주요 수주 발표, 선가 변화, 야드 가동률",
      "order_flow": "LNG선·컨테이너·군함 수주 동향",
      "outlook_next_week": "다음 주 조선 섹터 주목 이벤트"
    }},
    "aerospace": {{
      "weekly_performance": "우주·항공 섹터 동향",
      "key_development": "발사 성공/실패, 계약 수주, 규제 변화",
      "order_flow": "상업 우주·군사 위성 계약",
      "outlook_next_week": "예정된 발사, 실적 발표"
    }},
    "machinery": {{
      "weekly_performance": "산업기계 섹터 등락",
      "key_development": "CAT/DE 실적, PMI 발표, 리쇼어링 투자",
      "order_flow": "자본재 수주, 설비투자 동향",
      "outlook_next_week": "다음 주 제조업 지표·실적 일정"
    }},
    "steel": {{
      "weekly_performance": "철강 섹터 등락",
      "key_development": "철광석·원료탄 가격, 관세 동향, 수요 변화",
      "order_flow": "주요 철강사 판매량·수출 동향",
      "outlook_next_week": "원자재 가격·수요 전망"
    }},
    "nuclear_energy": {{
      "weekly_performance": "원전·에너지인프라 섹터 등락",
      "key_development": "원전 수주, SMR 승인, 우라늄 가격, 전력망 투자",
      "order_flow": "원전 수출 계약·국내 설비 발주",
      "outlook_next_week": "원전 관련 정책·계약 일정"
    }}
  }},

  "key_signals": [
    {{
      "name": "시그널명",
      "value": "수치",
      "unit": "단위",
      "change": "주간 변화",
      "significance": "high|medium|low",
      "description": "투자자 관점 해석"
    }}
  ],

  "market_outlook": {{
    "base": "향후 2~4주 기본 시나리오",
    "bull": "강세 시나리오",
    "bear": "약세 시나리오"
  }},

  "investment_ideas": [
    {{
      "ticker": "종목코드",
      "name": "종목명",
      "direction": "long|short|neutral",
      "rationale": "중기 투자 근거 (수주사이클·트렌드·밸류에이션 기반)",
      "time_horizon": "1M|3M|1Y",
      "theme": "테마",
      "catalyst": "핵심 촉매",
      "target_price": null,
      "stop_loss": null
    }}
  ],

  "sector_rotation": {{
    "inflow_themes":  ["이번 주 자금 유입 테마"],
    "outflow_themes": ["이번 주 자금 유출 테마"],
    "rotation_signal": "섹터 로테이션 해석 1~2문장"
  }},

  "risks": ["리스크 1", "리스크 2", "리스크 3"],

  "telegram_summary": "📊 산업재 주간 리뷰 {week}\\n\\n[주간 핵심 변화 1줄]\\n\\n주간 수익률\\n🔺방산: [%] | 🚢조선: [%]\\n🚀우주: [%] | ⚙️기계: [%]\\n🏗️철강: [%] | ☢️원전: [%]\\n\\n💡주간 최우선 종목: [종목명]\\n[근거 1~2줄]\\n\\n⚠️ 주요 리스크: [1줄]"
}}
"""


# ══════════════════════════════════════════════
# 월간 분석 프롬프트
# ══════════════════════════════════════════════

MONTHLY_ANALYSIS_PROMPT = """
=== 산업재 월간 심층 분석 ({month}) ===

이번 달 산업재 섹터의 중장기 트렌드, 수주 사이클, 구조적 변화를 심층 분석하세요.

--- 월간 시장 데이터 ---
{market_snapshot}

--- 월간 뉴스 다이제스트 ---
{news_digest}

--- 수주·지표 요약 ---
{order_summary}

---

월간 분석은 **구조적 트렌드**와 **6~12개월 투자 포지셔닝**에 집중하세요.

다음 JSON 스키마로 응답하세요:

{{
  "summary": [
    "이달의 가장 중요한 구조적 변화",
    "중장기 투자 기회 요약",
    "핵심 리스크 요약"
  ],
  "sentiment": "bullish|bearish|neutral|mixed",
  "confidence": 0.0~1.0,

  "structural_trends": [
    {{
      "theme": "테마명",
      "trend_name": "트렌드명 (예: K-방산 수출 슈퍼사이클)",
      "description": "이 트렌드의 배경·규모·지속성 (3~5문장)",
      "investment_thesis": "투자 논리: 왜 지금 이 트렌드에 투자해야 하는가",
      "key_beneficiaries_kr": ["국내 수혜 종목 1", "종목 2"],
      "key_beneficiaries_global": ["글로벌 수혜 종목 1", "종목 2"],
      "timeline": "트렌드 예상 지속 기간",
      "risk_factors": ["핵심 리스크 1", "리스크 2"]
    }}
  ],

  "order_cycle_analysis": {{
    "defense_cycle": "방산 수주사이클 현황 및 전망 (2~3문장)",
    "shipbuilding_cycle": "조선 수주사이클: 수주잔량·선가·인도일정 분석",
    "nuclear_pipeline": "원전 수주 파이프라인: 체코·폴란드·이집트 등 현황",
    "machinery_capex": "산업기계·인프라 설비투자 사이클 분석"
  }},

  "korea_industrials_outlook": {{
    "competitive_advantage": "한국 산업재가 글로벌에서 강한 분야",
    "market_share_trend": "시장점유율 트렌드 (상승/유지/하락 테마별)",
    "key_risks_to_korea": "한국 산업재 특유의 리스크 (환율·노사·원자재)",
    "top_picks_kr": ["최우선 한국 산업재 종목 3개"]
  }},

  "key_signals": [
    {{
      "name": "월간 핵심 시그널",
      "value": "수치",
      "unit": "단위",
      "change": "월간 변화",
      "significance": "high|medium|low",
      "description": "중장기 투자 의미"
    }}
  ],

  "market_outlook": {{
    "base": "향후 3~6개월 기본 시나리오 (구체적)",
    "bull": "강세 시나리오: 트리거 + 목표 수준",
    "bear": "약세 시나리오: 위험 요인 + 대응 전략"
  }},

  "investment_ideas": [
    {{
      "ticker": "종목코드",
      "name": "종목명",
      "direction": "long|short|neutral",
      "rationale": "3~6개월 투자 근거 (구체적 수치와 사이클 포함)",
      "time_horizon": "3M|6M|1Y",
      "theme": "테마",
      "catalyst": "핵심 촉매 이벤트 (분기 실적, 수주 발표 등)",
      "target_price": null,
      "stop_loss": null
    }}
  ],

  "portfolio_strategy": {{
    "overweight_themes": ["비중 확대 권고 테마"],
    "underweight_themes": ["비중 축소 권고 테마"],
    "hedges": ["산업재 포트폴리오 헷지 방법"],
    "rationale": "포트폴리오 전략 근거 2~3문장"
  }},

  "risks": [
    "중장기 리스크 1 (구체적)",
    "중장기 리스크 2",
    "중장기 리스크 3"
  ],

  "telegram_summary": "📊 산업재 월간 리뷰 {month}\\n\\n[이달의 핵심 트렌드]\\n\\n📈 구조적 투자 테마\\n1. [테마 1]: [근거]\\n2. [테마 2]: [근거]\\n3. [테마 3]: [근거]\\n\\n🎯 월간 Top Picks\\n• [종목 1] — [근거]\\n• [종목 2] — [근거]\\n\\n⚠️ 핵심 리스크: [1~2줄]"
}}
"""
