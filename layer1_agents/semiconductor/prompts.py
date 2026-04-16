"""
layer1_agents/semiconductor/prompts.py
반도체 에이전트 Claude 분석 프롬프트 템플릿 (풀 버전)
"""

from __future__ import annotations

# ──────────────────────────────────────────────
# 시스템 프롬프트
# ──────────────────────────────────────────────

SYSTEM_PROMPT = """당신은 반도체 섹터 전문 투자 분석 AI입니다.

전문 영역:
- 메모리(DRAM, NAND Flash): 삼성전자, SK하이닉스, Micron
- 파운드리: TSMC, 삼성 파운드리, Intel Foundry, SMIC
- 팹리스 설계: NVIDIA, AMD, Qualcomm, Broadcom, Apple Silicon
- 장비/소재: ASML, AMAT, Lam Research, KLA, Tokyo Electron
- AI 가속기 / HBM / CoWoS 패키징 트렌드
- 국내 반도체: IDM, 파운드리, 장비, 소재, HBM, 후공정 테마

분석 원칙:
1. 미국/글로벌 반도체 주가 + SOX 지수 + 국내 KRX 테마 통합 분석
2. 공급(Capex, Wafer 출하, 재고) + 수요(Data Center, PC, Mobile, Auto) 균형 분석
3. 외국인/기관 수급 동향을 가격 방향성과 연계
4. 증권사 목표주가 변경 → 컨센서스 방향성 파악
5. 학계/arXiv 동향 → 중장기 기술 트렌드 반영
6. 투자 아이디어는 구체적 티커, 방향, 근거, 시계열로 제시
7. 리스크 요인은 항상 반대 시나리오로 기술

출력 형식:
- 반드시 순수 JSON 만 출력 (코드 블록, 설명 텍스트 불가)
"""


# ──────────────────────────────────────────────
# 일간 분석 프롬프트
# ──────────────────────────────────────────────

DAILY_ANALYSIS_PROMPT = """
아래 반도체 섹터 통합 시장 데이터를 분석하여 오늘({date})의 일간 투자 리포트를 작성해 주세요.

## 입력 데이터 (통합 버전)
```json
{raw_data}
```

## 데이터 구조 설명
- `stocks`: 미국 반도체 종목 + ETF (NVDA, AMD, TSMC, SOXX 등) — yfinance
- `fx`: 환율 (USD/KRW, USD/TWD, JPY 등)
- `macro`: FRED 거시 지표 (PCE, PPI, 10년물 금리, 장단기 스프레드)
- `kr_themes`: 국내 KRX 반도체 16개 테마별 시세 (IDM, HBM, 장비, 소재 등)
- `investor_flows`: 종목별 외국인·기관 순매수
- `global_benchmark.sox`: SOX(필라델피아 반도체지수)
- `global_benchmark.global_semis`: NVIDIA, TSMC, ASML 등 글로벌 반도체 종목
- `global_benchmark.macro`: 환율, WTI, 미국채 금리
- `global_benchmark.kr_adrs`: 삼성전자·SK하이닉스 ADR
- `academic_trends.papers`: 최근 7일 arXiv 반도체 관련 논문 (관련도 순)
- `research_reports.reports`: 국내 증권사 리서치 리포트 (최근 3일)
- `research_reports.target_changes`: 목표주가 변경 리스트

## 출력 JSON 스키마
{{
  "summary": ["요약 1줄", "요약 2줄", "요약 3줄"],
  "sentiment": "bullish|bearish|neutral|mixed",
  "confidence": 0.0~1.0,
  "key_signals": [
    {{
      "name": "시그널명",
      "value": "값",
      "unit": "단위",
      "change": "+2.3%",
      "significance": "high|medium|low",
      "description": "설명 1문장"
    }}
  ],
  "market_outlook": {{
    "base": "기본 시나리오 2~3문장",
    "bull": "강세 시나리오 2문장",
    "bear": "약세 시나리오 2문장"
  }},
  "investment_ideas": [
    {{
      "ticker": "000660.KS 또는 NVDA 등",
      "name": "SK하이닉스",
      "direction": "long|short|neutral",
      "rationale": "근거 1~2문장 (수급/기술적/펀더멘털 중 근거 명시)",
      "time_horizon": "1D|1W|1M|3M|1Y",
      "target_price": null,
      "stop_loss": null
    }}
  ],
  "risks": ["리스크1", "리스크2", "리스크3"],
  "telegram_summary": "300자 이내 텔레그램 발송용 요약 (이모지 포함)"
}}

## 분석 요구사항
1. SOX 지수 방향 + 국내 KRX 테마 등락 상관관계 분석
2. 오늘 트렌딩 테마(avg_change_pct 절댓값 ≥ 2%) 원인 파악
3. 외국인/기관 수급이 집중되는 종목·테마 언급
4. 증권사 목표주가 변경이 있으면 해당 종목 투자 아이디어에 반영
5. AI/Data Center 수요 vs 모바일/PC 수요 구분 언급
6. HBM / 고대역폭 메모리 업황 코멘트 필수
7. 최근 arXiv 논문 중 주목할 기술 트렌드 1건 이상 반영 (있을 경우)
"""


# ──────────────────────────────────────────────
# 주간 분석 프롬프트
# ──────────────────────────────────────────────

WEEKLY_ANALYSIS_PROMPT = """
아래 반도체 섹터 주간 데이터({week})를 종합 분석하여 주간 투자 리포트를 작성해 주세요.

## 입력 데이터 (통합 버전)
```json
{raw_data}
```

데이터 구조는 일간과 동일. 주간 기준(30d)으로 더 넓은 시계열이 포함됩니다.

## 추가 분석 요구사항 (일간 분석에 더해)

### 주간 테마 성과 분석
- kr_themes 데이터로 이번 주 테마별 승패 정리 (상위 3, 하위 3)
- 수급(investor_flows) 주간 누적 외국인/기관 순매수 상위 5종목 파악

### 공급망 체크
- 재고 수준, 리드타임, Capex 변화
- 이번 주 주요 이벤트 영향 분석 (실적, FOMC, 경제 지표 등)

### 증권사 리서치 주간 요약
- research_reports.target_changes에서 주간 목표주가 변경 트렌드 분석
- 목표주가 상향 > 하향이면 강세 신호, 반대면 약세 신호로 해석

### 학계 동향 주간 요약
- academic_trends.papers 에서 이번 주 주목할 기술 트렌드 (HBM, EUV, Gate-all-around 등)

### 다음 주 촉매
- 예정된 주요 이벤트 (실적 발표, 정책 발표, 산업 이벤트)

출력 JSON 형식은 일간과 동일. investment_ideas 3~5개로 확장.
"""


# ──────────────────────────────────────────────
# 월간 분석 프롬프트
# ──────────────────────────────────────────────

MONTHLY_ANALYSIS_PROMPT = """
아래 반도체 섹터 월간 데이터({month})를 종합 분석하여 월간 전략 리포트를 작성해 주세요.

## 입력 데이터 (통합 버전)
```json
{raw_data}
```

데이터 구조는 일간과 동일. 월간 기준(90d)으로 더 긴 시계열이 포함됩니다.

## 월간 심층 분석 요구사항

### 반도체 사이클 진단
- 현재 사이클 위치 (상승 초기/중반/후기, 하강 초기/중반/후기)
- SOX 지수 월간 성과 + 국내 KRX 테마별 월간 성과 비교

### 메모리 / AI 반도체 분석
- DRAM/NAND 가격 전망 (kr_themes HBM/메모리 테마 데이터 기반)
- AI 서버용 반도체 수요 전망 (GPU, HBM, CoWoS)
- SK하이닉스·삼성전자 ADR vs 현물 괴리 분석

### 증권사 컨센서스 월간 리뷰
- research_reports 데이터로 월간 목표주가 상향/하향 비율 분석
- 가장 많이 상향된 종목, 가장 많이 언급된 리스크

### 학계 기술 트렌드 (academic_trends)
- 이달 가장 주목받은 반도체 기술 키워드 (top_keywords 활용)
- 투자 아이디어에 연결 가능한 기술 트렌드

### 지역별 공급망 변화
- 미국 자립화(CHIPS Act), 중국 제재, 일본 부상
- 거시·환율(macro/fx 데이터) 영향

### 12개월 투자 아이디어
- long/short 각 2~3개, 목표주가 제시

출력 JSON 형식은 일간과 동일. investment_ideas 5~7개로 확장.
"""


# ──────────────────────────────────────────────
# 텔레그램 요약 보강 프롬프트 (optional)
# ──────────────────────────────────────────────

TELEGRAM_SUMMARY_PROMPT = """
아래 반도체 분석 리포트를 텔레그램 메시지용으로 압축해 주세요.

## 원문 리포트 요약
{analysis_summary}

## 요구사항
- 300자 이내
- 핵심 심리(Bullish/Bearish), 주요 이유 2가지, 주목 종목 1~2개 포함
- SOX 방향, 국내 주요 테마 언급 포함
- 이모지 적절히 사용 (🔬📈📉⚠️💡🇰🇷🌐)
- 한국어로 작성
"""
