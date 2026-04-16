# 🚀 반도체 데일리 에이전트 — 로컬 실행 가이드

## 1단계: 프로젝트 설치

```powershell
# 원하는 위치에 압축 해제 후 이동
cd semiconductor_agent

# 가상환경 생성 (권장)
python -m venv venv
venv\Scripts\activate

# 의존성 설치
pip install -r requirements.txt
```

### 의존성 설치 순서 (문제 발생 시 개별 설치)
```powershell
# 핵심 (이것만 있으면 기본 동작)
pip install httpx beautifulsoup4

# 글로벌 벤치마크
pip install yfinance pandas

# PDF 파싱 (증권사 리포트)
pip install PyMuPDF

# AI 분석 (Claude API)
pip install anthropic

# 텔레그램 발송
pip install python-telegram-bot

# 유틸
pip install python-dotenv
```

---

## 2단계: 환경 설정

```powershell
# .env 파일 생성
copy .env.example .env
```

`.env` 파일을 열고 아래 내용 채우기:

```env
# 텔레그램 (나중에 해도 됨 — 없으면 콘솔 출력만)
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=

# Claude API (없으면 AI 분석 건너뜀, 로컬 레포트만 생성)
ANTHROPIC_API_KEY=
```

> **최소 실행**: .env 없이도 시세 수집 + 로컬 레포트 생성까지는 동작합니다.

---

## 3단계: 단계별 테스트

### ✅ Test 1: 종목 DB 확인
```powershell
python -c "
from config.stock_master import FIXED_THEMES, DYNAMIC_THEMES, get_all_stocks
stocks = get_all_stocks()
print(f'총 종목: {len(stocks)}개')
print(f'고정 테마: {list(FIXED_THEMES.keys())}')
print(f'동적 테마: {list(DYNAMIC_THEMES.keys())}')
"
```
**기대 결과**: 43개 종목, 8+8 테마 출력

### ✅ Test 2: 국내 시세 수집 (KRX 직접 API)
```powershell
python -c "
from crawler.krx_api import fetch_market_ohlcv, find_latest_trading_day

# 최근 영업일 자동 탐색
trading_day = find_latest_trading_day()
if not trading_day:
    print('최근 7일간 데이터 없음 (연휴 중?)')
else:
    ohlcv = fetch_market_ohlcv(trading_day)
    print(f'{trading_day} 기준 총 {len(ohlcv)}종목')
    for code, name in [('005930', '삼성전자'), ('000660', 'SK하이닉스')]:
        if code in ohlcv:
            d = ohlcv[code]
            print(f'{name}: {d[\"close\"]:,}원 ({d[\"change_pct\"]:+.2f}%)')
"
```
**기대 결과**: 삼성전자/SK하이닉스 종가 + 등락률

### ✅ Test 3: 글로벌 벤치마크 (yfinance)
```powershell
python -c "
import yfinance as yf
sox = yf.Ticker('^SOX')
hist = sox.history(period='5d')
if not hist.empty:
    latest = hist.iloc[-1]
    prev = hist.iloc[-2]
    change = (latest['Close'] - prev['Close']) / prev['Close'] * 100
    print(f\"SOX: {latest['Close']:,.1f} ({change:+.1f}%)\")

nvda = yf.Ticker('NVDA')
h = nvda.history(period='2d')
if not h.empty:
    print(f\"NVIDIA: \${h.iloc[-1]['Close']:.2f}\")
"
```
**기대 결과**: SOX 지수 + NVIDIA 가격

### ✅ Test 4: DB 초기화 + 저장 테스트
```powershell
python -c "
from db.database import SemiconductorDB
from config.stock_master import FIXED_THEMES, DYNAMIC_THEMES
from pathlib import Path

Path('data').mkdir(exist_ok=True)
db = SemiconductorDB('data/semiconductor.db')
db.sync_stock_master({**FIXED_THEMES, **DYNAMIC_THEMES})
stats = db.get_stats()
print(f'DB 통계: {stats}')
print('✅ DB 정상')
"
```

### ✅ Test 5: 크롤러 통합 테스트 (네이버 시세 + 테마별 집계)
```powershell
python -c "
import asyncio
from crawler.naver_finance import NaverFinanceCrawler, format_full_report
from config.stock_master import FIXED_THEMES, DYNAMIC_THEMES

async def test():
    crawler = NaverFinanceCrawler()
    # 고정 테마 중 IDM + HBM만 테스트
    test_themes = {
        'IDM': FIXED_THEMES['IDM'],
        'HBM': DYNAMIC_THEMES['HBM'],
        '장비': FIXED_THEMES['장비'],
    }
    results = await crawler.get_theme_data(test_themes, use_krx=True)
    
    for theme in results:
        print(f'\n[{theme.theme_name}] 평균 {theme.avg_change_pct:+.1f}%')
        for s in theme.stocks:
            print(f'  {s.name}: {s.price:,}원 ({s.change_pct:+.1f}%)')
    
    print(f'\n--- 텔레그램 미리보기 ---')
    print(format_full_report(results))

asyncio.run(test())
"
```
**기대 결과**: IDM/HBM/장비 테마별 종목 등락률 + 텔레그램 포맷

### ✅ Test 6: 전체 파이프라인 실행 (AI 없이)
```powershell
# main.py에서 ENABLE_AI = False로 변경 후 실행
python main.py
```
또는 환경변수로 제어:
```powershell
# .env에 ANTHROPIC_API_KEY가 없으면 자동으로 AI 건너뜀
python main.py
```

### ✅ Test 7: AI 포함 전체 실행 (Claude API 키 필요)
```powershell
# .env에 ANTHROPIC_API_KEY 설정 후
python main.py
```

### ✅ Test 8: 특정 날짜 실행
```powershell
# 최근 영업일 지정 (주말이면 데이터 없음)
python main.py --date 2026-03-27
```

### ✅ Test 9: 텔레그램 발송 테스트
```powershell
# .env에 TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID 설정 후
python main.py --telegram --token YOUR_TOKEN --chat-id YOUR_CHAT_ID
```

---

## 4단계: 텔레그램 봇 설정 (선택)

### 봇 생성
1. 텔레그램에서 `@BotFather` 검색 → `/newbot`
2. 봇 이름 입력 (예: `SemiDailyBot`)
3. 발급된 토큰을 `.env`의 `TELEGRAM_BOT_TOKEN`에 저장

### 채팅 ID 확인
1. 봇에게 아무 메시지 전송
2. 브라우저에서: `https://api.telegram.org/bot{YOUR_TOKEN}/getUpdates`
3. `"chat":{"id": 123456789}` 부분의 숫자를 `.env`의 `TELEGRAM_CHAT_ID`에 저장

### 개인 채널 만들기 (권장)
1. 텔레그램에서 채널 생성 (비공개)
2. 봇을 채널 관리자로 추가 (메시지 발송 권한 부여)
3. 채널 ID 확인: 채널에 메시지 보내고 getUpdates에서 확인
   - 채널 ID는 보통 `-100`으로 시작 (예: `-1001234567890`)

---

## 트러블슈팅

### KRX 데이터가 비어있음
- 주말/공휴일에는 데이터 없음 → `--date`로 최근 영업일 지정
- KRX API가 간헐적으로 타임아웃 → 재시도하면 대부분 해결

### yfinance 오류
- 네트워크 방화벽이 Yahoo Finance를 차단하는 경우 있음
- `pip install yfinance --upgrade`로 최신 버전 확인
- 글로벌 벤치마크 실패해도 나머지 파이프라인은 정상 동작

### PyMuPDF 설치 실패
- `pip install PyMuPDF` 대신 `pip install pymupdf` 시도
- 실패 시 PDF 파싱 없이도 리서치 목록 수집은 동작

### Claude API 오류
- API 키 확인: `echo %ANTHROPIC_API_KEY%`
- 키가 없으면 AI 분석 자동 건너뜀 (로컬 레포트만 생성)

### 인코딩 오류 (Windows)
```powershell
# PowerShell에서 UTF-8 강제
$env:PYTHONIOENCODING = "utf-8"
chcp 65001
python main.py
```

---

## 프로젝트 구조

```
semiconductor_agent/
├── .env.example          # 환경변수 템플릿
├── requirements.txt      # 의존성
├── main.py               # 메인 파이프라인 (700L)
├── config/
│   └── stock_master.py   # 43종목 · 16테마 (177L)
├── crawler/
│   ├── naver_finance.py  # 국내 시세+수급 (620L)
│   ├── global_benchmark.py # SOX,ADR,글로벌14종목 (573L)
│   ├── academic_trend.py # arXiv+RSS+스코어링 (854L)
│   └── research_report.py # 증권사 리서치+PDF (1,076L)
├── ai/
│   └── claude_engine.py  # AI 코멘터리+기업분석 (655L)
├── db/
│   └── database.py       # SQLite 7테이블 (437L)
├── data/                 # DB 파일 저장
└── reports/              # 레포트 텍스트 아카이브
```

---

## 커스터마이징 포인트

### 종목 추가/제거
`config/stock_master.py`에서 `FIXED_THEMES` 또는 `DYNAMIC_THEMES` 수정

### 급변동 기준 변경
`main.py`의 `PRICE_ALERT_THRESHOLD = 5.0` → 원하는 % 값

### AI 분석 켜기/끄기
`main.py`의 `ENABLE_AI = True/False`

### 글로벌 종목 추가
`crawler/global_benchmark.py`의 `GLOBAL_SEMIS` 딕셔너리에 티커 추가

### 학계 키워드 추가
`crawler/academic_trend.py`의 `TIER1_KEYWORDS`, `TIER2_KEYWORDS` 수정
