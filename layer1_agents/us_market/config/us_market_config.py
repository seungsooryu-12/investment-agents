"""
layer1_agents/us_market/config/us_market_config.py
미국 주식시장 에이전트 설정 — 티커, FRED 시리즈, 임계값
"""

# ──────────────────────────────────────────────
# 주요 지수 ETF (yfinance 티커 기준)
# ──────────────────────────────────────────────
INDEX_TICKERS: dict[str, str] = {
    "S&P500":       "^GSPC",
    "NASDAQ":       "^IXIC",
    "DOW":          "^DJI",
    "Russell2000":  "^RUT",
    "S&P500_ETF":   "SPY",
    "NASDAQ_ETF":   "QQQ",
}

# ──────────────────────────────────────────────
# 공포·탐욕 및 변동성 지표
# ──────────────────────────────────────────────
VOLATILITY_TICKERS: dict[str, str] = {
    "VIX":       "^VIX",    # CBOE 변동성 지수
    "VIX3M":     "^VIX3M",  # 3개월 VIX
    "VVIX":      "^VVIX",   # VIX의 VIX (변동성의 변동성)
    "SKEW":      "^SKEW",   # S&P500 꼬리리스크 지수
    "SP500_BUY": "SPHB",    # High Beta ETF (위험선호 프록시)
    "SP500_DEF": "SPLV",    # Low Volatility ETF (방어 프록시)
}

# ──────────────────────────────────────────────
# 섹터 ETF (SPDR 섹터 시리즈)
# ──────────────────────────────────────────────
SECTOR_TICKERS: dict[str, str] = {
    "기술":       "XLK",   # Technology
    "금융":       "XLF",   # Financials
    "헬스케어":   "XLV",   # Health Care
    "에너지":     "XLE",   # Energy
    "산업재":     "XLI",   # Industrials
    "임의소비재": "XLY",   # Consumer Discretionary
    "필수소비재": "XLP",   # Consumer Staples
    "소재":       "XLB",   # Materials
    "유틸리티":   "XLU",   # Utilities
    "부동산":     "XLRE",  # Real Estate
    "통신서비스": "XLC",   # Communication Services
}

# ──────────────────────────────────────────────
# 매그니피센트 7 (시장 주도주)
# ──────────────────────────────────────────────
MAG7_TICKERS: dict[str, str] = {
    "Apple":     "AAPL",
    "Microsoft": "MSFT",
    "NVIDIA":    "NVDA",
    "Amazon":    "AMZN",
    "Alphabet":  "GOOGL",
    "Meta":      "META",
    "Tesla":     "TSLA",
}

# ──────────────────────────────────────────────
# 시장 폭(Breadth) 및 유동성 지표
# ──────────────────────────────────────────────
BREADTH_TICKERS: dict[str, str] = {
    "SP500_EW":     "RSP",    # S&P500 Equal Weight (집중도 측정)
    "NYSE_COMP":    "^NYA",   # NYSE 종합
    "HY_BOND":      "HYG",    # High Yield Bond ETF (신용위험)
    "IG_BOND":      "LQD",    # Investment Grade Bond ETF
    "TIPS":         "TIP",    # 물가연동채 (실질금리 프록시)
    "GOLD":         "GLD",    # 금 ETF (위험회피 지표)
    "USD_IDX":      "UUP",    # 달러 인덱스 ETF
    "10Y_YIELD":    "^TNX",   # 미국 10년 국채 금리
    "2Y_YIELD":     "^IRX",   # 미국 2년 국채 금리
}

# ──────────────────────────────────────────────
# FRED 시리즈 — 주식시장 맥락 지표
# ──────────────────────────────────────────────
FRED_MARKET_SERIES: dict[str, str] = {
    # 신용 스프레드
    "hy_oas":       "BAMLH0A0HYM2",   # ICE BofA US High Yield OAS
    "ig_oas":       "BAMLC0A0CM",     # ICE BofA US Corp Investment Grade OAS
    "hy_bb_oas":    "BAMLH0A1HYBBOAS", # BB-rated HY OAS

    # 금리 환경
    "fedfunds":     "FEDFUNDS",       # 연방기금금리
    "t10y2y":       "T10Y2Y",         # 10년-2년 스프레드 (수익률 곡선)
    "t10y3m":       "T10Y3M",         # 10년-3개월 스프레드
    "real10y":      "DFII10",         # 실질 10년 금리 (TIPS)

    # 시장 심리
    "margin_debt":  "BOGMBASE",       # 통화 기반 (유동성 프록시)
    "m2":           "M2SL",           # M2 통화량
}

# ──────────────────────────────────────────────
# 임계값 설정
# ──────────────────────────────────────────────
VOLATILITY_THRESHOLD_PCT: float = 1.5    # 지수 일간 변동률 경고 임계값 (%)
SECTOR_ROTATION_THRESHOLD_PCT: float = 2.0  # 섹터 상대강도 경고 임계값 (%)
VIX_FEAR_THRESHOLD: float = 25.0         # VIX 공포 임계값
VIX_PANIC_THRESHOLD: float = 35.0        # VIX 패닉 임계값
HY_SPREAD_CAUTION: float = 400.0         # HY 스프레드 주의 임계값 (bps)
HY_SPREAD_DANGER: float = 600.0          # HY 스프레드 위험 임계값 (bps)
YIELD_INVERSION_THRESHOLD: float = 0.0   # 수익률 역전 임계값

# ──────────────────────────────────────────────
# 수집 기간 맵
# ──────────────────────────────────────────────
PERIOD_MAP: dict[str, str] = {
    "daily":   "5d",
    "weekly":  "1mo",
    "monthly": "3mo",
}

# ──────────────────────────────────────────────
# 시가총액 20위 (Mag7 제외) — 미국 대형주 허브
# ──────────────────────────────────────────────
TOP20_EX_MAG7_TICKERS: dict[str, str] = {
    "Berkshire":    "BRK-B",   # 버크셔 해서웨이
    "Broadcom":     "AVGO",    # 브로드컴 (반도체/소프트웨어)
    "JPMorgan":     "JPM",     # JP모건 체이스
    "Eli Lilly":    "LLY",     # 일라이 릴리 (바이오)
    "ExxonMobil":   "XOM",     # 엑슨모빌
    "Walmart":      "WMT",     # 월마트
    "Visa":         "V",       # 비자
    "UnitedHealth": "UNH",     # 유나이티드헬스
    "Mastercard":   "MA",      # 마스터카드
    "Costco":       "COST",    # 코스트코
    "Oracle":       "ORCL",    # 오라클
    "Netflix":      "NFLX",    # 넷플릭스
    "J&J":          "JNJ",     # 존슨앤드존슨
    "P&G":          "PG",      # 프록터앤드갬블
    "Home Depot":   "HD",      # 홈 디포
    "BofA":         "BAC",     # 뱅크오브아메리카
    "Chevron":      "CVX",     # 쉐브론
    "Salesforce":   "CRM",     # 세일즈포스
    "AMD":          "AMD",     # AMD
    "AbbVie":       "ABBV",    # 애브비
}

# ──────────────────────────────────────────────
# 섹터 색상 (HTML 리포트용)
# ──────────────────────────────────────────────
SECTOR_COLORS: dict[str, str] = {
    "기술":       "#6366f1",
    "금융":       "#0ea5e9",
    "헬스케어":   "#22c55e",
    "에너지":     "#f59e0b",
    "산업재":     "#8b5cf6",
    "임의소비재": "#ec4899",
    "필수소비재": "#14b8a6",
    "소재":       "#84cc16",
    "유틸리티":   "#f97316",
    "부동산":     "#06b6d4",
    "통신서비스": "#a855f7",
}
