"""
layer1_agents/fx/config/fx_config.py
FX 에이전트 설정 — 통화쌍, 지표, 임계값
"""

# ── 분석 대상 통화 쌍 (yfinance 티커 기준) ──
CURRENCY_PAIRS: dict[str, str] = {
    "USD/KRW": "KRW=X",
    "USD/CNY": "CNY=X",
    "USD/JPY": "JPY=X",
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "EUR/KRW": "EURKRW=X",
    "JPY/KRW": "JPYKRW=X",
    "CNY/KRW": "CNYKRW=X",
}

# ── 달러 인덱스 및 관련 지표 ──
INDICES: dict[str, str] = {
    "DXY":   "DX-Y.NYB",   # 달러 인덱스
    "US10Y": "^TNX",        # 미국 10년 국채 금리
    "US02Y": "^IRX",        # 미국 2년 국채 금리
    "VIX":   "^VIX",        # 변동성 지수
    "GOLD":  "GC=F",        # 금 선물
}

# ── 변동률 임계값 ──
VOLATILITY_THRESHOLD_PCT: float = 0.8   # 이 값(%) 이상이면 특이사항 플래그

# ── 교차검증 설정 ──
CROSS_VALIDATION_THRESHOLD_PCT: float = 0.15   # 소스 간 차이 허용치(%)

# Finnhub 통화쌍 매핑 (OANDA 포맷)
FINNHUB_PAIRS: dict[str, str] = {
    "USD/KRW": "OANDA:USD_KRW",
    "USD/CNY": "OANDA:USD_CNH",
    "USD/JPY": "OANDA:USD_JPY",
    "EUR/USD": "OANDA:EUR_USD",
    "GBP/USD": "OANDA:GBP_USD",
}

# Alpha Vantage 통화쌍 매핑
ALPHA_VANTAGE_PAIRS: dict[str, tuple[str, str]] = {
    "USD/KRW": ("USD", "KRW"),
    "USD/CNY": ("USD", "CNY"),
    "USD/JPY": ("USD", "JPY"),
    "EUR/USD": ("EUR", "USD"),
    "GBP/USD": ("GBP", "USD"),
}

# ── 차트 색상 ──
CHART_COLORS: dict[str, str] = {
    "USD/KRW": "#E24B4A",
    "USD/CNY": "#D85A30",
    "USD/JPY": "#378ADD",
    "EUR/USD": "#1D9E75",
    "GBP/USD": "#534AB7",
    "EUR/KRW": "#BA7517",
    "JPY/KRW": "#D4537E",
    "CNY/KRW": "#639922",
    "DXY":     "#185FA5",
}

# ── 수집 기간 맵 ──
PERIOD_MAP: dict[str, str] = {
    "daily":   "5d",
    "weekly":  "30d",
    "monthly": "90d",
}
