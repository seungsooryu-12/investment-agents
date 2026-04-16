"""
layer1_agents/macro/config/macro_config.py

거시경제 에이전트 전역 상수·설정 파일.
fetcher.py 에 분산되어 있던 FRED 시리즈 ID, ETF 티커, BOK 시리즈를
한 곳으로 통합하여 관리한다.
"""

from __future__ import annotations

# ──────────────────────────────────────────────
# FRED 시리즈 ID 정의
# ──────────────────────────────────────────────

# 1. 금리 / 중앙은행 정책
FRED_INTEREST_RATES: dict[str, str] = {
    "fed_funds_rate":     "FEDFUNDS",              # 연준 기준금리 (월간)
    "us_2y":              "DGS2",                  # 2년 국채 금리 (일간)
    "us_10y":             "DGS10",                 # 10년 국채 금리 (일간)
    "us_20y":             "DGS20",                 # 20년 국채 금리 (일간)
    "us_30y":             "DGS30",                 # 30년 국채 금리 (일간)
    "yield_spread_10y2y": "T10Y2Y",               # 장단기 스프레드 10Y-2Y (일간)
    "yield_spread_10y3m": "T10Y3M",               # 10년-3개월 스프레드 (일간)
    "mortgage_30y":       "MORTGAGE30US",          # 30년 고정 모기지
    "real_rate_10y":      "REAINTRATREARAT10Y",   # 실질 10년 금리
}

# 2. 인플레이션 / PCE
FRED_INFLATION: dict[str, str] = {
    "cpi_all":       "CPIAUCSL",   # CPI 전체 (월간)
    "cpi_core":      "CPILFESL",   # Core CPI 에너지·식품 제외 (월간)
    "pce":           "PCE",        # PCE 소비지출 (월간)
    "pce_core":      "PCEPILFE",   # Core PCE — Fed 선호 지표 (월간)
    "ppi_all":       "PPIACO",     # PPI 전체 (월간)
    "breakeven_5y":  "T5YIE",      # 5년 기대인플레이션
    "breakeven_10y": "T10YIE",     # 10년 기대인플레이션
}

# 3. GDP / 생산
FRED_GDP: dict[str, str] = {
    "gdp_nominal":     "GDP",               # 명목 GDP (분기)
    "gdp_real":        "GDPC1",             # 실질 GDP (분기)
    "gdp_growth":      "A191RL1Q225SBEA",   # 실질 GDP 성장률 (분기, %)
    "industrial_prod": "INDPRO",            # 산업생산지수 (월간)
    "capacity_util":   "TCU",               # 제조업 가동률 (월간)
}

# 4. 고용
FRED_EMPLOYMENT: dict[str, str] = {
    "nonfarm_payroll":  "PAYEMS",          # 비농업 고용 (월간)
    "unemployment":     "UNRATE",          # 실업률 (월간)
    "initial_claims":   "ICSA",            # 초기 실업청구 (주간)
    "continued_claims": "CCSA",            # 연속 실업청구 (주간)
    "job_openings":     "JTSJOL",          # JOLTS 일자리 공고 (월간)
    "participation":    "CIVPART",         # 경제활동참가율 (월간)
    "avg_hourly_earn":  "CES0500000003",   # 평균 시간당 임금 (월간)
}

# 5. 소비
FRED_CONSUMER: dict[str, str] = {
    "retail_sales":    "RSAFS",    # 소매판매 (월간)
    "consumer_sent":   "UMCSENT",  # 미시간대 소비자심리 (월간)
    "personal_income": "PI",       # 개인소득 (월간)
    "personal_spend":  "PCE",      # 개인소비지출 (PCE와 동일)
}

# 6. PMI / 무역
FRED_PMI_TRADE: dict[str, str] = {
    "ism_manufacturing": "NAPM",       # ISM 제조업 PMI (월간)
    "ism_services":      "NMFCI",      # ISM 서비스업 PMI (월간)
    "trade_balance":     "BOPGSTB",    # 미국 무역수지 (월간)
    "exports":           "EXPGSC96",   # 수출 실질 (월간)
    "imports":           "IMPGSC96",   # 수입 실질 (월간)
}

# ──────────────────────────────────────────────
# yfinance 티커
# ──────────────────────────────────────────────

BOND_ETF_TICKERS: list[str] = [
    "TLT",   # iShares 20+ Year Treasury Bond
    "IEF",   # iShares 7-10 Year Treasury Bond
    "SHY",   # iShares 1-3 Year Treasury Bond
    "HYG",   # iShares iBoxx High Yield Corporate Bond
    "LQD",   # iShares iBoxx Investment Grade Corporate Bond
    "TIP",   # iShares TIPS Bond
]

GLOBAL_ETF_TICKERS: list[str] = [
    "EEM",   # iShares MSCI Emerging Markets
    "VWO",   # Vanguard FTSE Emerging Markets
    "EFA",   # iShares MSCI EAFE (선진국 주식)
    "FXI",   # iShares China Large-Cap
    "EWJ",   # iShares MSCI Japan
    "EWZ",   # iShares MSCI Brazil
]

MARKET_ETF_TICKERS: list[str] = [
    "SPY",   # S&P 500
    "QQQ",   # Nasdaq-100
    "DIA",   # Dow Jones Industrial Average
    "^VIX",  # CBOE Volatility Index
]

FX_TICKERS: list[str] = [
    "USDKRW=X",   # 달러/원
    "USDJPY=X",   # 달러/엔
    "EURUSD=X",   # 유로/달러
    "DX-Y.NYB",   # 달러 인덱스 (DXY)
    "USDCNH=X",   # 달러/위안
]

# ──────────────────────────────────────────────
# 한국은행 ECOS 시리즈 코드
# ──────────────────────────────────────────────

BOK_SERIES: list[dict[str, str]] = [
    {
        "stat_code":   "722Y001",
        "item_code":   "0101000",
        "name":        "bok_base_rate",
        "period_type": "M",
        "label":       "한국은행 기준금리",
    },
    {
        "stat_code":   "901Y009",
        "item_code":   "0",
        "name":        "bok_cpi",
        "period_type": "M",
        "label":       "소비자물가지수",
    },
    {
        "stat_code":   "817Y002",
        "item_code":   "5022000",
        "name":        "kr_bond_3y",
        "period_type": "D",
        "label":       "국고채 3년 유통수익률",
    },
    {
        "stat_code":   "817Y002",
        "item_code":   "5024000",
        "name":        "kr_bond_10y",
        "period_type": "D",
        "label":       "국고채 10년 유통수익률",
    },
    {
        "stat_code":   "731Y003",
        "item_code":   "0000100",
        "name":        "kr_m2",
        "period_type": "M",
        "label":       "광의통화(M2) 평잔",
    },
]

# ──────────────────────────────────────────────
# 리포트 타입별 수집 파라미터
# ──────────────────────────────────────────────

FRED_LIMIT_BY_TYPE: dict[str, int] = {
    "daily":   6,
    "weekly":  12,
    "monthly": 24,
}

ETF_PERIOD_BY_TYPE: dict[str, str] = {
    "daily":   "10d",
    "weekly":  "30d",
    "monthly": "90d",
}

# 주간 지표(초기실업청구 등) 수집 시 더 많은 포인트 수집
WEEKLY_SERIES_KEYS: frozenset[str] = frozenset({"initial_claims", "continued_claims"})
WEEKLY_SERIES_LIMIT: int = 8
