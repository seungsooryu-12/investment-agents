# 🛢️ Commodities Agent — 통합 설계 문서

> **문서 버전**: v1.0 (2026.04.03)
> **작성 목적**: Cowork에서 코드 구현 시 참조용
> **시스템 위치**: `layer1_agents/commodities/`
> **상위 시스템**: 멀티 에이전트 투자 분석 시스템 (Layer 1 — 12개 에이전트 중 #4)

---

## 1. 에이전트 개요

| 항목 | 내용 |
|------|------|
| Agent ID | `commodities` |
| 담당 영역 | 원유·천연가스·석탄·금·은·구리·농산물·전략광물(텅스텐·리튬·희토류) |
| 데이터 소스 | yfinance, EIA API, USDA WASDE, USGS MCS, 중국현물가 크롤링, 뉴스RSS |
| 출력 주기 | 일간(평일 07:00) / 주간(일요일) / 월간(월말) |
| 출력 형식 | JSON 리포트(Layer2 연동) + 텔레그램 요약 메시지 |
| 교차 참조 | FX Agent(달러↔원자재), Macro Agent(금리↔금), Geopolitics Agent(중동·중국 리스크) |
| 필요 API 키 | EIA API 1개 (`.env`에 `EIA_API_KEY=xxxxx`) |

---

## 2. 디렉토리 구조

```
layer1_agents/commodities/
├── agent.py                        # BaseAgent 상속, run() 파이프라인
├── fetcher.py                      # 데이터 수집 통합 오케스트레이터
├── prompts.py                      # Claude 분석용 프롬프트 템플릿 3종
│
├── config/
│   ├── commodity_master.py         # 원자재 티커·분류 마스터
│   └── thresholds.py               # 급등락 알림 기준치 + 이벤트 트리거 조건
│
├── collectors/
│   ├── yfinance_collector.py       # 선물 가격·ETF OHLCV 데이터
│   ├── eia_collector.py            # 미국 원유·가스 재고·생산량
│   ├── usda_collector.py           # 곡물 수급 보고서 (WASDE)
│   ├── lme_collector.py            # 비철금속 (구리·알루미늄)
│   ├── strategic_minerals_collector.py  # 텅스텐·리튬·희토류 (크롤링+ETF)
│   └── news_collector.py           # 원자재 관련 뉴스 헤드라인
│
├── analyzer/
│   ├── claude_engine.py            # Claude API 호출 + 응답 파싱
│   ├── technical.py                # 기술적 지표 (MA, RSI, MACD, 볼린저)
│   └── correlation.py              # 원자재 간 / 매크로 상관관계 분석
│
├── reporter/
│   ├── daily_report.py             # 일간 리포트 생성 (JSON + 텍스트)
│   ├── weekly_report.py            # 주간 리포트 생성
│   └── telegram_formatter.py       # 텔레그램 마크다운 메시지 포맷
│
└── data/
    └── commodities.db              # SQLite (가격 히스토리, 재고, 분석 로그)
```

---

## 3. 추적 대상 전체 목록

### 3-1. 에너지

| 코드 | 원자재 | yfinance 티커 | 단위 | 비고 |
|------|-------|--------------|------|------|
| WTI | WTI 원유 | `CL=F` | $/bbl | NYMEX |
| BRENT | 브렌트유 | `BZ=F` | $/bbl | ICE |
| NG | 천연가스 | `NG=F` | $/MMBtu | NYMEX |
| RBOB | 휘발유 | `RB=F` | $/gal | NYMEX |
| COAL | 뉴캐슬 석탄 | `MTF=F` | $/t | ICE, 유동성 낮음 주의 |

### 3-2. 귀금속

| 코드 | 원자재 | yfinance 티커 | 단위 |
|------|-------|--------------|------|
| GOLD | 금 | `GC=F` | $/oz |
| SILVER | 은 | `SI=F` | $/oz |
| PLATINUM | 백금 | `PL=F` | $/oz |

### 3-3. 산업금속

| 코드 | 원자재 | yfinance 티커 | 단위 |
|------|-------|--------------|------|
| COPPER | 구리 | `HG=F` | $/lb |
| ALUMINUM | 알루미늄 | `ALI=F` | $/t |

### 3-4. 농산물

| 코드 | 원자재 | yfinance 티커 | 단위 |
|------|-------|--------------|------|
| CORN | 옥수수 | `ZC=F` | ¢/bu |
| WHEAT | 밀 | `ZW=F` | ¢/bu |
| SOYBEAN | 대두 | `ZS=F` | ¢/bu |

### 3-5. 전략광물 (Critical Minerals)

| 코드 | 원자재 | 선물 티커 | 단위 | 가격 소스 | 비고 |
|------|-------|---------|------|---------|------|
| TUNGSTEN | 텅스텐(APT) | 없음 | $/mtu | USGS, Asian Metal 크롤링 | 중국 공급 83% |
| LITHIUM_CARBONATE | 탄산리튬(Li₂CO₃) | 없음 | CNY/t | Shanghai Metals Market | 배터리 핵심 |
| LITHIUM_HYDROXIDE | 수산화리튬(LiOH) | 없음 | CNY/t | Shanghai Metals Market | 하이니켈 양극재용 |
| RARE_EARTH_NDPR | 희토류(NdPr oxide) | 없음 | CNY/kg | USGS, 중국 크롤링 | 영구자석 핵심 |
| RARE_EARTH_DY | 희토류(Dy oxide) | 없음 | $/kg | USGS, 중국 크롤링 | 중국 수출규제 민감 |

### 3-6. 관련 ETF

| 티커 | ETF명 | 추적 대상 |
|------|------|---------|
| DBC | Invesco DB Commodity | 원자재 종합 인덱스 |
| USO | US Oil Fund | WTI 원유 |
| GLD | SPDR Gold | 금 |
| COPX | Global X Copper Miners | 구리 채굴주 |
| LIT | Global X Lithium & Battery Tech | 리튬·배터리 밸류체인 |
| REMX | VanEck Rare Earth/Strategic Metals | 희토류·전략광물 |
| BATT | Amplify Lithium & Battery Tech | 배터리 기술주 |
| PICK | iShares MSCI Global Metals & Mining | 글로벌 광산주 |

### 3-7. KRX 관련주 (고정 시드 + 동적 매핑)

**고정 시드 종목**:

| 테마 | 종목 |
|------|------|
| 에너지 | SK이노베이션(096770), S-Oil(010950) |
| 금/귀금속 | 풍산(058430) |
| 곡물/비료 | 미래생명자원(006800) |
| 리튬/배터리소재 | LG에너지솔루션(373220), 삼성SDI(006400), LG화학(051910), 에코프로비엠(247540), 에코프로(086520) |
| 희토류/자석 | 제이에스링크(365270), 포스코인터내셔널(047050) |
| 텅스텐 | 금강공업(014280) |

**동적 매핑**: 네이버금융 테마주 크롤링으로 실시간 관련주 자동 업데이트
- 에너지 테마, 2차전지 테마, 희토류 테마 등 네이버금융 테마 페이지 파싱
- 새 종목 탐지 시 자동 추가, 테마 이탈 시 제거

---

## 4. 데이터 소스 API 스펙

### 4-1. yfinance (선물 가격 + ETF)

- **설치**: `pip install yfinance`
- **API 키**: 불필요
- **호출 방식**:

```python
import yfinance as yf

# 다중 티커 한번에 수집
tickers = ["CL=F","BZ=F","GC=F","SI=F","HG=F","NG=F",
           "ZC=F","ZW=F","ZS=F","MTF=F","PL=F","RB=F","ALI=F"]
data = yf.download(tickers, period="5d", interval="1d", group_by="ticker")

# ETF
etfs = ["DBC","USO","GLD","COPX","LIT","REMX","BATT","PICK"]
etf_data = yf.download(etfs, period="5d", interval="1d", group_by="ticker")

# 뉴스 헤드라인
ticker = yf.Ticker("CL=F")
news = ticker.news  # list of dict
```

- **응답**: Pandas DataFrame (Date, Open, High, Low, Close, Volume)
- **제한사항**:
  - 과도한 호출 시 IP 차단 가능 → 일 1~2회 배치 수집 권장
  - `MTF=F` (석탄) 유동성 낮아 데이터 누락 가능 → fallback 대비
  - 일봉 최대 ~20년 히스토리

### 4-2. EIA API v2 (원유·가스 재고·생산량)

- **Base URL**: `https://api.eia.gov/v2/`
- **API 키**: 무료 등록 필요 (https://www.eia.gov/opendata/)
- **`.env`**: `EIA_API_KEY=your_key_here`

**핵심 엔드포인트**:

| 경로 | 데이터 | 발표 주기 |
|-----|-------|---------|
| `petroleum/sum/sndw/data/` | 주간 석유 현황 (원유재고 핵심) | 매주 수요일 |
| `petroleum/stoc/wstk/data/` | 석유제품별 주간 재고 상세 | 매주 수요일 |
| `petroleum/crd/crpdn/data/` | 원유 생산량 | 월간 |
| `petroleum/pri/spt/data/` | 현물가격 (WTI, Brent) | 일간 |
| `natural-gas/stor/wkly/data/` | 천연가스 주간 저장량 | 매주 목요일 |
| `coal/shipments/data/` | 석탄 출하량 | 분기 |
| `steo/data/` | 단기 에너지 전망 (STEO) | 월간 |

**요청 예시 (주간 원유 재고)**:

```python
import requests, os

API_KEY = os.getenv("EIA_API_KEY")
url = "https://api.eia.gov/v2/petroleum/sum/sndw/data/"
params = {
    "api_key": API_KEY,
    "frequency": "weekly",
    "data[0]": "value",
    "facets[process][]": "SAE",      # Ending Stocks (기말재고)
    "facets[product][]": "EPC0",     # Crude Oil (원유)
    "sort[0][column]": "period",
    "sort[0][direction]": "desc",
    "length": 52,                     # 최근 52주
}
resp = requests.get(url, params=params)
data = resp.json()["response"]["data"]
```

**주요 facet 코드**:

| product 코드 | 의미 |
|-------------|------|
| `EPC0` | Crude Oil (원유) |
| `EPM0F` | Motor Gasoline (가솔린) |
| `EPD0` | Distillate Fuel Oil (경유) |
| `EPRRE` | Strategic Petroleum Reserve (SPR) |

| process 코드 | 의미 |
|-------------|------|
| `SAE` | Ending Stocks (기말재고) |
| `SWB` | Weekly Imports |
| `SWC` | Weekly Change (주간 변동) |

**응답 형식**:

```json
{
  "response": {
    "total": 52,
    "data": [
      {
        "period": "2026-03-28",
        "duoarea": "NUS",
        "product": "EPC0",
        "process": "SAE",
        "value": "442300",
        "units": "MBBL"
      }
    ]
  }
}
```

**제한사항**:
- 최대 5,000 rows/요청 → 초과 시 `offset` 파라미터로 페이지네이션
- value는 **string으로 반환** → int/float 변환 필수
- 단위: MBBL(천 배럴), MMCF(백만 큐빅피트) 등

### 4-3. USDA WASDE (곡물 수급)

- **형식**: REST API 없음 → CSV/Excel 직접 다운로드 + 파싱
- **API 키**: 불필요

**소스 URL**:
- 통합 CSV: `https://www.usda.gov/oce/commodity/wasde/wasde_consolidated.csv` (2010~현재, 매월 업데이트)
- 최신 PDF: `https://www.usda.gov/oce/commodity/wasde/wasdeMMYY.pdf`
- Cornell 아카이브: `https://usda.library.cornell.edu/concern/publications/3t945q76s`
- Python 파서: `wasdeparser` 패키지 활용 가능

**2026년 발표 일정**:
Jan 12, Feb 10, Mar 10, **Apr 9**, May 12, Jun 11, Jul 10, Aug 12, Sep 11, Oct 9, Nov 10, Dec 10

**수집 대상 핵심 필드**:

| 작물 | 핵심 지표 |
|------|---------|
| Corn (옥수수) | Production, Ending Stocks, Stocks-to-Use Ratio |
| Wheat (밀) | Production, Exports, Ending Stocks |
| Soybeans (대두) | Crush, Exports, Ending Stocks |
| 공통 | World Production, World Ending Stocks, 전월 대비 변동(서프라이즈) |

**코드 패턴**:

```python
class USDACollector:
    WASDE_CSV_URL = "https://www.usda.gov/oce/commodity/wasde/wasde_consolidated.csv"

    def fetch_latest(self) -> dict:
        df = pd.read_csv(self.WASDE_CSV_URL)
        latest = df[df["Report Month"] == df["Report Month"].max()]
        result = {}
        for crop in ["Corn", "Wheat", "Soybeans"]:
            crop_data = latest[latest["Commodity"] == crop]
            result[crop] = self._parse_crop(crop_data)
        return result

    def get_surprise(self, current, previous) -> dict:
        """전월 대비 변동 = 서프라이즈 계산"""
        ...
```

**제한사항**:
- 월 1회 발표 → 이벤트 트리거형 수집
- PDF 텍스트 추출 필요 시 PyMuPDF 활용

### 4-4. USGS Mineral Commodity Summaries (전략광물)

- **형식**: REST API 없음 → CSV 데이터 릴리즈 + PDF 보고서
- **API 키**: 불필요

**소스 URL**:
- 데이터 카탈로그: `https://data.usgs.gov/datacatalog/`
- MCS 최신판: `https://pubs.usgs.gov/publication/mcs2026`
- 광물별 데이터 릴리즈 (CSV): `https://data.usgs.gov/datacatalog/data/USGS:{ID}`

**커버리지**:

| 광물 | 주요 데이터 | 업데이트 | 중국 점유율 |
|------|-----------|---------|-----------|
| Tungsten | APT 가격, 생산량, 수입량, 매장량 | 연간 (매년 1월 말) | ~83% (채굴) |
| Lithium | 탄산리튬 가격, 생산량, 매장량 | 연간 | ~70% (정련) |
| Rare Earths | REO 생산량, 수입의존도, 국가별 점유 | 연간 | ~70%(채굴), ~90%(정련) |

**2025 Critical Minerals List**: 텅스텐, 리튬, 희토류 전원 포함 (총 60개 광물)

**제한사항**:
- 공식 REST API 없음
- 데이터 1~2년 지연 (2026년 MCS = 2025년 데이터)
- 실시간 가격 추적은 크롤링 또는 ETF 간접 추적으로 보완

### 4-5. 전략광물 현물가 크롤링

선물시장이 없는 전략광물의 현물가를 수집하는 크롤링 레이어.

| 소스 | URL | 데이터 | 방식 |
|------|-----|-------|------|
| Shanghai Metals Market | `smm.cn` | 탄산리튬, 수산화리튬 (CNY/t) | requests + BeautifulSoup |
| Asian Metal | `asianmetal.com` | APT 텅스텐 ($/mtu) | requests + BeautifulSoup |
| Mining.com | `mining.com/markets` | 리튬, 희토류 시세 | requests + BeautifulSoup |

**Fallback 전략** (크롤링 실패 시):
1. ETF 가격으로 간접 추정 (LIT → 리튬, REMX → 희토류)
2. 직전 수집 데이터 유지 + "데이터 미갱신" 플래그
3. USGS 월간/연간 데이터로 장기 추세만 반영

**코드 패턴**:

```python
class StrategicMineralsCollector:
    async def fetch_all(self) -> dict:
        return {
            "lithium":     await self._fetch_lithium(),
            "tungsten":    await self._fetch_tungsten(),
            "rare_earth":  await self._fetch_rare_earth(),
            "etfs":        await self._fetch_etfs(),
        }

    async def _fetch_lithium(self):
        # 1순위: Shanghai Metals Market 크롤링
        # 2순위: LIT ETF 간접 추적
        # 3순위: USGS 월간 데이터
        ...

    async def _fetch_tungsten(self):
        # 1순위: Asian Metal APT 가격 크롤링
        # 2순위: USGS Mineral Commodity Summaries
        ...

    async def _fetch_rare_earth(self):
        # 1순위: 중국 현물가 크롤링 (NdPr, Dy)
        # 2순위: REMX ETF 간접 추적
        # 3순위: USGS 월간 데이터
        ...

    async def _fetch_etfs(self):
        return yf.download(
            ["LIT", "REMX", "BATT", "PICK"],
            period="5d", interval="1d"
        )
```

### 4-6. 뉴스 수집 (RSS + yfinance)

| 소스 | 방식 | 데이터 |
|------|------|-------|
| Reuters Commodities | RSS (`feedparser`) | 글로벌 원자재 뉴스 |
| EIA Today in Energy | RSS | 에너지 전망 단신 |
| yfinance Ticker.news | 내장 메서드 | 각 선물 티커별 뉴스 |

**RSS URL**:

```python
RSS_FEEDS = {
    "reuters_commodities":
        "https://www.reutersagency.com/feed/?taxonomy=best-sectors&post_type=best&best-sectors=commodities-energy",
    "eia_today":
        "https://www.eia.gov/rss/todayinenergy.xml",
}
```

---

## 5. 실행 파이프라인

### 5-1. 일간 리포트 (`agent.py → run_daily()`)

```
run_daily()
  │
  ├── Step 1. 데이터 수집 (fetcher.py → collectors/ 6개 모듈 병렬 호출)
  │   ├── yfinance_collector    → 선물 OHLCV + ETF 가격
  │   ├── eia_collector         → 원유/가스 재고 (수요일만 신규 데이터)
  │   ├── usda_collector        → WASDE (월 1회, 발표일만 신규 데이터)
  │   ├── lme_collector         → 구리/알루미늄 LME
  │   ├── strategic_minerals    → 텅스텐/리튬/희토류 + ETF
  │   └── news_collector        → 뉴스 헤드라인 수집
  │   → raw_data: dict
  │
  ├── Step 2. 기술적 분석 (analyzer/technical.py)
  │   → 주요 4종(WTI, 금, 구리, 옥수수) MA/RSI/MACD/볼린저
  │   → technical_data: dict
  │
  ├── Step 3. 상관관계 분석 (analyzer/correlation.py)
  │   → DXY↔금, 유가↔인플레, 구리↔PMI 등
  │   → correlation_data: dict
  │
  ├── Step 4. Claude AI 분석 (analyzer/claude_engine.py)
  │   → 프롬프트#1(일간 시황) 호출
  │   → 이벤트 트리거 조건 충족 시 프롬프트#2(심층분석) 추가 호출
  │   → analysis_json: dict
  │
  ├── Step 5. 리포트 생성 (reporter/daily_report.py)
  │   → JSON 리포트 저장 (outputs/commodities/daily/YYYY-MM-DD.json)
  │   → 텍스트 리포트 저장
  │
  ├── Step 6. 텔레그램 메시지 생성 (reporter/telegram_formatter.py)
  │   → 프롬프트#3 호출 또는 로컬 포맷팅
  │   → 마크다운 메시지 생성
  │
  └── Step 7. 텔레그램 전송 + AgentReport 반환
      → shared/telegram_client.py 호출
      → Layer2 Discussion Engine에 전달할 AgentReport 객체 반환
```

### 5-2. 주간 리포트 (`agent.py → run_weekly()`)

```
run_weekly()
  ├── 최근 5일 일간 데이터 로드 (data/commodities.db)
  ├── 주간 변동률 + 추세 계산
  ├── 주간 수급 변화 요약 (EIA 재고 추이, WASDE 변동 등)
  ├── Claude AI 주간 종합 분석
  ├── 주간 리포트 JSON 저장 + 텔레그램 전송
  └── AgentReport 반환 → Layer2로 전달
```

---

## 6. 데일리 리포트 섹션 구성

```
Section A. 원자재 시장 스냅샷
  - 에너지 / 귀금속 / 산업금속 / 농산물 / 전략광물 가격표
  - 전일 대비 등락률 + 주간/월간 변동률

Section B. 핵심 이벤트 & 수급
  - EIA 주간 재고 변동 (수요일 발표 시)
  - OPEC+ 동향, 지정학 이슈
  - 계절성 팩터 (난방/냉방 시즌, 파종/수확기)
  - 전략광물: 중국 수출규제, 배터리/전기차 수요, 공급망 리스크

Section C. 기술적 분석
  - 주요 4종(WTI, 금, 구리, 옥수수) 차트 시그널
  - 지지/저항 레벨, 추세 판단

Section D. 상관관계 & 매크로 연계
  - 달러인덱스(DXY) → 원자재 전반
  - 실질금리 → 금 가격 방향성
  - 중국 PMI → 구리·철광석·석탄 수요
  - 인플레이션 기대 → 원자재 포지셔닝

Section E. AI 코멘터리 (Claude)
  - 종합 시황 해석
  - 투자 시사점 (Base/Bull/Bear 시나리오)
  - Geopolitics Agent 교차 참조 신호

Section F. 국내 연관주 동향
  - 에너지/소재/배터리 KRX 종목 등락
  - 원자재 가격 변동 → KRX 수혜/피해 분석
```

---

## 7. 프롬프트 설계 (3종)

### 7-1. 프롬프트 #1 — 일간 시황 분석 (메인)

```python
DAILY_ANALYSIS_PROMPT = """
당신은 원자재 시장 전문 애널리스트입니다.
아래 데이터를 기반으로 오늘의 원자재 시황을 분석하세요.

## 제공 데이터
{market_data}

## 분석 요구사항

### A. 시장 스냅샷 요약
- 에너지/귀금속/산업금속/농산물/전략광물 각 카테고리별
  전일 대비 등락과 핵심 원인 1-2문장

### B. 오늘의 핵심 이벤트 (최대 3개)
- 각 이벤트가 어떤 원자재에 어떤 경로로 영향을 주는지
- 수급(Supply/Demand) 프레임으로 설명
- 해당 이벤트의 지속성 판단 (일시적 vs 구조적)

### C. 수급 포인트
- EIA 재고 데이터가 있으면: 예상 vs 실제 괴리 해석
- OPEC+ 동향, 계절성, 중국 수요 시그널 중 해당 사항
- 전략광물(리튬·텅스텐·희토류): 중국 수출규제,
  배터리/전기차 수요 변화, 공급망 리스크

### D. 매크로 연계 분석
- 달러인덱스(DXY) 방향 → 원자재 전반 영향
- 실질금리 → 금 가격 방향성
- 중국 경기지표(PMI, 부동산) → 구리·철광석·석탄 수요
- 인플레이션 기대 변화 → 원자재 전반 포지셔닝

### E. 기술적 시그널 해석
{technical_data}
- 주요 원자재의 기술적 지표가 펀더멘털과 일치하는지 판단
- 괴리가 있으면 어느 쪽이 선행 시그널인지 의견 제시

### F. 투자 시사점
- Base/Bull/Bear 3개 시나리오 각각 1-2문장
- 국내 투자자 관점에서 원자재 가격 변동이
  KRX 에너지/소재/배터리 업종에 미치는 영향
- 향후 1주 모니터링 포인트 3개

## 출력 형식
반드시 아래 JSON 형식으로만 응답하세요.
```json
{{
  "snapshot": {{
    "energy": "...",
    "precious_metals": "...",
    "industrial_metals": "...",
    "agriculture": "...",
    "strategic_minerals": "..."
  }},
  "key_events": [
    {{"event": "...", "impact": "...", "duration": "temporary|structural"}}
  ],
  "supply_demand": "...",
  "macro_linkage": "...",
  "technical_opinion": "...",
  "investment_implications": {{
    "base": "...",
    "bull": "...",
    "bear": "..."
  }},
  "krx_impact": "...",
  "monitoring_points": ["...", "...", "..."],
  "sentiment": "bullish|neutral_bullish|neutral|neutral_bearish|bearish",
  "confidence": 0.0~1.0
}}
```
"""
```

### 7-2. 프롬프트 #2 — 이벤트 심층 분석 (트리거형)

EIA 재고 발표, OPEC 회의, WASDE 보고서 등 특정 이벤트 발생 시 자동 트리거.

```python
EVENT_DEEP_DIVE_PROMPT = """
당신은 원자재 시장 전문 애널리스트입니다.
아래 이벤트에 대한 심층 분석을 수행하세요.

## 이벤트 정보
- 유형: {event_type}
- 데이터: {event_data}
- 시장 사전 기대치: {consensus}

## 분석 요구사항

### 1. 서프라이즈 분석
- 실제 vs 예상 괴리폭과 방향
- 해당 서프라이즈의 역사적 맥락 (최근 10회 발표 대비 어느 수준인지)

### 2. 파급 경로
- 1차 영향: 해당 원자재 직접 가격 반응
- 2차 영향: 연관 원자재로의 전이
  (예: 원유재고 → 가솔린/디스틸레이트 → 석유화학)
- 3차 영향: 타 자산군으로의 전이
  (예: 금 급등 → 달러 약세 시그널 → 신흥국 통화)

### 3. 포지셔닝 시사점
- 단기(1주) / 중기(1개월) 가격 전망
- 국내 관련주 영향 (에너지/소재/배터리)

## 출력 형식
JSON으로 응답하세요.
```json
{{
  "event_summary": "...",
  "surprise_level": "big_beat|small_beat|inline|small_miss|big_miss",
  "historical_context": "...",
  "primary_impact": "...",
  "secondary_impact": "...",
  "tertiary_impact": "...",
  "short_term_outlook": "...",
  "medium_term_outlook": "...",
  "krx_implications": "...",
  "action_items": ["...", "..."]
}}
```
"""
```

### 7-3. 프롬프트 #3 — 텔레그램 요약

```python
TELEGRAM_SUMMARY_PROMPT = """
아래 원자재 일간 분석 결과를 텔레그램 메시지로 요약하세요.

## 분석 결과
{analysis_json}

## 형식 규칙
- 이모지 활용하여 가독성 확보
- 총 15줄 이내로 압축
- 등락률은 🔴(-) 🟢(+) 로 표시
- 핵심 숫자(가격, 변동률, 재고)는 반드시 포함
- 마지막에 "📌 모니터링" 섹션으로 향후 주시 포인트

## 출력 예시
🛢️ *원자재 데일리* (2026.04.03)

*에너지*
WTI $68.2 🔴-1.8% | 브렌트 $72.1 🔴-1.5%
천연가스 $2.85 🟢+3.2% | 석탄 $138 🔴-0.5%

*금속*
금 $2,350 🟢+0.8% | 구리 $4.12 🔴-2.1%

*전략광물*
탄산리튬 ¥78,500/t 🟢+1.2%
NdPr ¥485/kg ➖보합

*농산물*
옥수수 458¢ 🔴-0.3% | 밀 612¢ 🟢+1.1%

💡 *핵심*: {{1줄 시황 요약}}

📌 *모니터링*
1. {{포인트1}}
2. {{포인트2}}
3. {{포인트3}}
"""
```

---

## 8. 이벤트 트리거 조건 (`config/thresholds.py`)

```python
# ── 프롬프트#2 자동 트리거 조건 ──

EVENT_TRIGGERS = {
    # 정기 이벤트 (발표일 자동 트리거)
    "eia_inventory":      True,    # EIA 주간 재고 (매주 수요일)
    "eia_nat_gas":        True,    # EIA 천연가스 저장 (매주 목요일)
    "opec_meeting":       True,    # OPEC+ 회의일
    "wasde_report":       True,    # USDA WASDE (매월 ~10일)

    # 가격 급등락 트리거 (±% 이상 시)
    "price_spike": {
        "energy":         5.0,     # ±5%
        "precious_metals":3.0,     # ±3%
        "industrial_metals":4.0,   # ±4%
        "agriculture":    4.0,     # ±4%
        "strategic":      6.0,     # 전략광물은 변동성 커서 ±6%
    },

    # 뉴스 키워드 트리거
    "china_export_control": True,  # 중국 수출규제 뉴스 감지 시
    "opec_cut_extend":      True,  # OPEC 감산 연장/해제 뉴스
    "hurricane_gulf":       True,  # 멕시코만 허리케인 (정유시설 영향)
}

# ── 원유재고 서프라이즈 기준 ──

EIA_SURPRISE_THRESHOLDS = {
    "big_beat":   -5.0,   # 예상 대비 500만배럴 이상 감소 = 강세
    "small_beat": -2.0,
    "inline":      1.5,   # ±150만배럴 이내 = 예상 부합
    "small_miss":  2.0,
    "big_miss":    5.0,   # 예상 대비 500만배럴 이상 증가 = 약세
}
```

---

## 9. 표준 JSON 출력 스키마 (Layer2 연동)

모든 에이전트가 통일된 스키마로 출력 → Discussion Engine이 수집.

```json
{
  "agent_id": "commodities",
  "report_type": "daily",
  "timestamp": "2026-04-03T07:00:00+09:00",
  "period": "2026-04-02",
  "summary": "WTI 68.2달러(-1.8%), EIA 원유재고 예상 상회로 약세. 금은 안전자산 수요에 $2,350 돌파.",
  "sentiment": "neutral_bearish",
  "confidence": 0.72,
  "key_signals": [
    "EIA 원유재고 +3.2M bbl (예상 +1.5M) → 공급 과잉 시그널",
    "금 $2,350 돌파, 실질금리 하락 + 지정학 리스크 반영",
    "구리 중국 PMI 부진에 약세, $4.10 지지선 테스트"
  ],
  "market_outlook": {
    "base": "유가 65-72 박스권 유지, 금 상승추세 지속",
    "bull": "OPEC 추가감산 시 유가 75+ 가능, 리튬 중국 수요 회복 시 반등",
    "bear": "미국 경기침체 시그널 → 원자재 전반 수요 둔화"
  },
  "investment_ideas": [
    "금 ETF(GLD) 비중 확대 고려",
    "구리 관련주 저가 매수 관점 모니터링"
  ],
  "risks": [
    "중국 부동산 침체 장기화 → 산업금속 수요 하방",
    "OPEC+ 감산 합의 붕괴 가능성"
  ],
  "cross_reference": {
    "fx_impact": "달러 강세 → 원자재 전반 하방 압력",
    "geopolitics": "중동 리스크 프리미엄 유지, 중국 희토류 수출규제 모니터링",
    "macro": "실질금리 하락 → 금 수혜, 경기선행지표 혼조"
  },
  "telegram_summary": "🛢️ [원자재 데일리] ...",
  "raw_data_refs": [
    "outputs/commodities/daily/2026-04-03_raw.json"
  ]
}
```

---

## 10. 기술적 분석 모듈 (`analyzer/technical.py`)

**의존성**: `pip install TA-Lib` (C 라이브러리 사전 설치 필요)

**분석 대상**: 주요 4종 — WTI(`CL=F`), 금(`GC=F`), 구리(`HG=F`), 옥수수(`ZC=F`)

```python
import talib
import yfinance as yf

class TechnicalAnalyzer:
    TARGETS = {
        "WTI":  "CL=F",
        "GOLD": "GC=F",
        "COPPER":"HG=F",
        "CORN": "ZC=F",
    }

    def analyze(self, ticker: str, period: str = "6mo") -> dict:
        df = yf.download(ticker, period=period, interval="1d")
        close = df["Close"].values.flatten()
        high  = df["High"].values.flatten()
        low   = df["Low"].values.flatten()

        return {
            "ticker": ticker,
            "last_close": float(close[-1]),
            "ma_20":  float(talib.SMA(close, 20)[-1]),
            "ma_60":  float(talib.SMA(close, 60)[-1]),
            "ma_120": float(talib.SMA(close, 120)[-1]),
            "rsi_14": float(talib.RSI(close, 14)[-1]),
            "macd":   self._calc_macd(close),
            "bb":     self._calc_bollinger(close),
            "trend":  self._determine_trend(close),
        }

    def analyze_all(self) -> dict:
        return {name: self.analyze(ticker) for name, ticker in self.TARGETS.items()}
```

---

## 11. 상관관계 분석 모듈 (`analyzer/correlation.py`)

| 상관 쌍 | 의미 | 정상 범위 |
|---------|------|---------|
| DXY ↔ Gold | 달러 강세 → 금 약세 (역상관) | -0.3 ~ -0.7 |
| WTI ↔ Inflation Exp. | 유가 상승 → 인플레 기대 상승 | +0.4 ~ +0.7 |
| Copper ↔ China PMI | 중국 제조업 → 구리 수요 | +0.3 ~ +0.6 |
| Gold ↔ Real Rate | 실질금리 하락 → 금 상승 (역상관) | -0.5 ~ -0.8 |
| WTI ↔ Coal | 에너지 대체재 연동 | +0.2 ~ +0.5 |
| Lithium ETF ↔ EV Sales | EV 판매 → 리튬 수요 | +0.4 ~ +0.7 |

---

## 12. DB 스키마 (`data/commodities.db`)

```sql
-- 일간 가격 히스토리
CREATE TABLE daily_prices (
    date        TEXT NOT NULL,
    ticker      TEXT NOT NULL,
    category    TEXT NOT NULL,  -- energy/precious/industrial/agriculture/strategic
    open        REAL,
    high        REAL,
    low         REAL,
    close       REAL,
    volume      INTEGER,
    change_pct  REAL,
    PRIMARY KEY (date, ticker)
);

-- EIA 재고 데이터
CREATE TABLE eia_inventory (
    period      TEXT NOT NULL,
    product     TEXT NOT NULL,  -- EPC0, EPM0F, EPD0, EPRRE
    process     TEXT NOT NULL,  -- SAE, SWB, SWC
    value       REAL,
    units       TEXT,
    surprise    REAL,           -- 실제 - 예상
    PRIMARY KEY (period, product, process)
);

-- 전략광물 현물가
CREATE TABLE strategic_prices (
    date        TEXT NOT NULL,
    mineral     TEXT NOT NULL,  -- tungsten, li_carbonate, li_hydroxide, ndpr, dy
    price       REAL,
    currency    TEXT,           -- USD, CNY
    unit        TEXT,
    source      TEXT,           -- smm, asian_metal, usgs, etf_proxy
    PRIMARY KEY (date, mineral)
);

-- 분석 로그
CREATE TABLE analysis_log (
    date        TEXT NOT NULL,
    report_type TEXT NOT NULL,  -- daily, weekly, monthly, event
    sentiment   TEXT,
    confidence  REAL,
    token_input INTEGER,
    token_output INTEGER,
    model       TEXT,
    PRIMARY KEY (date, report_type)
);

-- WASDE 곡물 수급
CREATE TABLE wasde_data (
    report_date TEXT NOT NULL,
    commodity   TEXT NOT NULL,  -- Corn, Wheat, Soybeans
    metric      TEXT NOT NULL,  -- production, ending_stocks, exports, stu_ratio
    value       REAL,
    prev_value  REAL,           -- 전월 값 (서프라이즈 계산용)
    region      TEXT,           -- US, World
    PRIMARY KEY (report_date, commodity, metric, region)
);
```

---

## 13. 의존성 목록 (requirements.txt 추가분)

```
# Commodities Agent 전용
yfinance>=0.2.31
TA-Lib>=0.4.28
feedparser>=6.0
beautifulsoup4>=4.12
requests>=2.31
wasdeparser>=0.2          # USDA WASDE 파서 (optional)
```

**시스템 레벨** (TA-Lib C 라이브러리):
```bash
# Ubuntu/Debian
sudo apt-get install ta-lib

# Windows (미리 빌드된 whl 사용)
pip install TA_Lib-0.4.28-cp311-cp311-win_amd64.whl
```

---

## 14. `.env` 추가 항목

```env
# 기존
ANTHROPIC_API_KEY=sk-ant-xxxxx
TELEGRAM_BOT_TOKEN=xxxxx
TELEGRAM_CHAT_ID=xxxxx

# Commodities Agent 추가
EIA_API_KEY=xxxxx
```

---

## 15. Cowork 작업 순서 (권장)

```
1단계: config/ 파일 생성
  → commodity_master.py (티커 마스터)
  → thresholds.py (트리거 조건)

2단계: collectors/ 구현 (데이터 수집 레이어)
  → yfinance_collector.py (가장 먼저, 핵심 backbone)
  → eia_collector.py (원유재고)
  → news_collector.py (뉴스)
  → lme_collector.py
  → usda_collector.py
  → strategic_minerals_collector.py (크롤링, 마지막)

3단계: analyzer/ 구현 (분석 레이어)
  → technical.py (기술적 지표)
  → correlation.py (상관관계)
  → claude_engine.py (Claude API 연동)

4단계: reporter/ 구현 (리포트 생성)
  → daily_report.py
  → telegram_formatter.py
  → weekly_report.py

5단계: 통합
  → fetcher.py (수집 오케스트레이터)
  → agent.py (BaseAgent 상속, 전체 파이프라인)
  → prompts.py (프롬프트 3종)

6단계: 테스트 & 텔레그램 연동
  → 단위 테스트 (각 collector 개별)
  → 통합 테스트 (전체 파이프라인)
  → 텔레그램 메시지 포맷 확인
```

---

## 16. 교차 참조 맵 (Cross-Reference)

```
Commodities Agent
  │
  ├── → FX Agent:       달러인덱스 → 원자재 가격 영향 수신
  ├── → Macro Agent:    금리·인플레 → 금·원유 방향성 수신
  ├── → Geopolitics:    중동·중국 리스크 → 에너지·전략광물 영향 수신
  │
  ├── ← Industrials:    구리·철강 수요 시그널 제공
  ├── ← KRX Agent:      에너지/소재/배터리 종목 모멘텀 제공
  └── ← Consumer:       곡물 가격 → 식품 인플레 영향 제공
```

---

*End of Document*
