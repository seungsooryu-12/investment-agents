# 프로젝트: 멀티 에이전트 투자 분석 시스템
# Investment Agents — 자동화 투자 리서치 파이프라인

---

## 프로젝트 목적
12개의 테마별 AI 에이전트가 각자 데이터를 수집·분석하여
일간/주간/월간 투자 리포트를 생성하고 텔레그램으로 전송한다.
매주 월요일, 에이전트 간 토론을 거쳐 최종 종합 투자 보고서를 발행한다.

---

## 폴더 구조
investment_agents/
├── main.py                        # 전체 시스템 진입점
├── requirements.txt
├── .env                           # API 키 (절대 수정 금지)
├── config/
│   ├── settings.yaml              # 에이전트 on/off, 실행 주기
│   ├── agent_weights.yaml         # 토론 시 에이전트 신뢰 가중치
│   ├── sources.yaml               # 데이터 소스 URL 매핑
│   └── schedule.yaml              # cron 스케줄
├── shared/                        # 전 에이전트 공통 모듈
│   ├── base_agent.py              # 모든 에이전트의 부모 클래스 (ABC)
│   ├── schema.py                  # 표준 AgentReport JSON 스키마
│   ├── claude_client.py           # Claude API 래퍼
│   ├── telegram_client.py         # 텔레그램 공통 발송
│   ├── data_fetcher.py            # 공통 데이터 수집 유틸
│   └── utils.py                   # 날짜, 로깅, 경로 유틸
├── layer1_agents/                 # Layer 1: 12개 테마 에이전트
│   ├── macro/
│   ├── semiconductor/             # ✅ 기존 코드 이식 완료
│   ├── fx/                        # ✅ 기존 코드 이식 완료
│   ├── commodities/
│   ├── biotech/
│   ├── us_market/
│   ├── krx/
│   ├── quant/
│   ├── industrials/
│   ├── financials/
│   ├── consumer/
│   └── geopolitics/
│   # 각 에이전트 폴더 내부 구조:
│   # ├── agent.py      → BaseAgent 상속, fetch_data() + analyze() 구현
│   # ├── fetcher.py    → 해당 테마 전용 데이터 수집
│   # └── prompts.py    → Claude 분석용 프롬프트 템플릿
├── layer2_discussion/             # Layer 2: 에이전트 간 토론
│   ├── engine.py                  # 토론 조율 메인
│   ├── collector.py               # 각 에이전트 JSON 수집
│   ├── debate.py                  # Bull/Bear 논쟁 시뮬레이션
│   └── consensus.py               # 합의점 도출
├── layer3_orchestrator/           # Layer 3: 최종 종합 보고서
│   ├── master.py                  # Orchestrator 메인
│   ├── report_builder.py          # 최종 보고서 조립
│   └── prompts.py
├── scheduler/                     # 스케줄 관리
│   ├── runner.py                  # APScheduler 실행기
│   ├── daily_job.py               # 평일 오전 7시
│   ├── weekly_job.py              # 일요일 자정
│   └── monthly_job.py             # 월말
├── outputs/                       # 산출물 저장 (자동 생성)
│   ├── daily/YYYY-MM-DD/
│   ├── weekly/YYYY-WNN/
│   └── monthly/YYYY-MM/
└── logs/

---

## 핵심 설계 원칙

### 공통 JSON 출력 스키마 (shared/schema.py 기준)
모든 에이전트는 AgentReport 클래스를 반환해야 한다.
필드: agent_id, report_type, timestamp, period,
      summary(3줄), sentiment, confidence,
      key_signals[], market_outlook(base/bull/bear),
      investment_ideas[], risks[], telegram_summary, raw_data_refs[]

### BaseAgent 구조 (shared/base_agent.py 기준)
- ABC 추상 클래스
- 추상 메서드: fetch_data() → dict, analyze(raw_data) → AgentReport
- 공통 메서드: run(report_type) → 수집→분석→저장→텔레그램 파이프라인
- 모든 에이전트는 BaseAgent를 상속하고 fetch_data, analyze만 구현

### 데이터 소스 원칙
- 한국: OpenDART, KRX데이터포털, 한국은행ECOS, 통계청KOSIS, 금융감독원FISIS
- 해외: FRED, SEC EDGAR, yfinance, Alpha Vantage, Finnhub, EIA, USDA, GDELT
- 증권사 리포트: 네이버금융 리서치 HTML 파싱 + PDF 파싱(PyMuPDF)
- API 키는 반드시 .env에서 로드 (하드코딩 절대 금지)

### 에이전트 활성화 기준
settings.yaml의 enabled: true/false로만 제어
새 에이전트 추가 시: 폴더 생성 → BaseAgent 상속 → settings.yaml 한 줄 추가

### 실행 스케줄
- 평일 07:00: 활성화된 Layer1 에이전트 전체 일간 리포트 → 텔레그램 전송
- 일요일 00:00: 전 에이전트 주간 요약 → Layer2 Discussion Engine 실행
- 월요일 06:00: Layer3 Orchestrator → 최종 종합 보고서 → 텔레그램 전송
- 월말 금요일: 전 에이전트 월간 리뷰 → 포트폴리오 전략 보고서

### 코딩 규칙
- Python 3.11+, 전체 async/await 구조
- 모든 외부 호출은 try/except + 로깅 필수
- 파일 저장 경로는 utils.py의 get_output_path() 함수로 통일
- 텔레그램 발송은 telegram_client.py의 send_report() 하나로 통일
- 환경변수: python-dotenv 사용

### 현재 개발 상태
- ✅ 완료: semiconductor 에이전트 (8모듈, ~5000줄), fx 에이전트
- 🔄 진행 중: shared/ 공통 모듈, config/ 설정 파일
- ⏳ 예정: 나머지 10개 에이전트, layer2, layer3

---

## 작업 지시 시 참고사항
- 기존 semiconductor/fx 코드 스타일을 최대한 계승할 것
- 새 파일 생성 전 반드시 기존 파일 구조 확인 후 진행
- 한 세션에 하나의 모듈 또는 하나의 에이전트 단위로 작업
- 코드 생성 후 requirements.txt 의존성 자동 업데이트