"""
원자재 티커·분류 마스터 테이블
모든 추적 대상 원자재, ETF, KRX 관련주를 정의한다.
"""

from dataclasses import dataclass, field
from typing import Optional


# ──────────────────────────────────────────
# 원자재 분류 카테고리
# ──────────────────────────────────────────
CATEGORIES = [
    "energy",
    "precious_metals",
    "industrial_metals",
    "agriculture",
    "strategic_minerals",
]


# ──────────────────────────────────────────
# 선물 티커 마스터
# ──────────────────────────────────────────
@dataclass
class CommodityInfo:
    code: str                   # 내부 코드 (WTI, GOLD 등)
    name_kr: str                # 한국어 이름
    name_en: str                # 영어 이름
    ticker: Optional[str]       # yfinance 티커 (없으면 None)
    category: str               # 카테고리
    unit: str                   # 단위 ($/bbl, $/oz 등)
    exchange: str = ""          # 거래소
    notes: str = ""             # 비고


FUTURES_MASTER: dict[str, CommodityInfo] = {
    # ── 에너지 ──
    "WTI":      CommodityInfo("WTI",      "WTI 원유",    "WTI Crude Oil",    "CL=F",  "energy", "$/bbl",  "NYMEX"),
    "BRENT":    CommodityInfo("BRENT",    "브렌트유",     "Brent Crude Oil",  "BZ=F",  "energy", "$/bbl",  "ICE"),
    "NG":       CommodityInfo("NG",       "천연가스",      "Natural Gas",      "NG=F",  "energy", "$/MMBtu","NYMEX"),
    "RBOB":     CommodityInfo("RBOB",     "휘발유",       "RBOB Gasoline",    "RB=F",  "energy", "$/gal",  "NYMEX"),
    "COAL":     CommodityInfo("COAL",     "뉴캐슬 석탄",  "Newcastle Coal",   "MTF=F", "energy", "$/t",    "ICE", "유동성 낮음, 데이터 누락 가능"),

    # ── 귀금속 ──
    "GOLD":     CommodityInfo("GOLD",     "금",          "Gold",             "GC=F",  "precious_metals", "$/oz"),
    "SILVER":   CommodityInfo("SILVER",   "은",          "Silver",           "SI=F",  "precious_metals", "$/oz"),
    "PLATINUM": CommodityInfo("PLATINUM", "백금",         "Platinum",         "PL=F",  "precious_metals", "$/oz"),

    # ── 산업금속 ──
    "COPPER":   CommodityInfo("COPPER",   "구리",         "Copper",           "HG=F",  "industrial_metals", "$/lb"),
    "ALUMINUM": CommodityInfo("ALUMINUM", "알루미늄",     "Aluminum",         "ALI=F", "industrial_metals", "$/t"),

    # ── 농산물 ──
    "CORN":     CommodityInfo("CORN",     "옥수수",       "Corn",             "ZC=F",  "agriculture", "¢/bu"),
    "WHEAT":    CommodityInfo("WHEAT",    "밀",           "Wheat",            "ZW=F",  "agriculture", "¢/bu"),
    "SOYBEAN":  CommodityInfo("SOYBEAN",  "대두",         "Soybeans",         "ZS=F",  "agriculture", "¢/bu"),

    # ── 전략광물 (선물 없음, 크롤링/ETF 간접) ──
    "TUNGSTEN":           CommodityInfo("TUNGSTEN",           "텅스텐(APT)",     "Tungsten APT",         None, "strategic_minerals", "$/mtu",  notes="중국 공급 83%"),
    "LITHIUM_CARBONATE":  CommodityInfo("LITHIUM_CARBONATE",  "탄산리튬",         "Lithium Carbonate",    None, "strategic_minerals", "CNY/t",  notes="배터리 핵심"),
    "LITHIUM_HYDROXIDE":  CommodityInfo("LITHIUM_HYDROXIDE",  "수산화리튬",       "Lithium Hydroxide",    None, "strategic_minerals", "CNY/t",  notes="하이니켈 양극재용"),
    "RARE_EARTH_NDPR":    CommodityInfo("RARE_EARTH_NDPR",    "희토류(NdPr)",    "Rare Earth NdPr",     None, "strategic_minerals", "CNY/kg", notes="영구자석 핵심"),
    "RARE_EARTH_DY":      CommodityInfo("RARE_EARTH_DY",      "희토류(Dy)",      "Rare Earth Dy",       None, "strategic_minerals", "$/kg",   notes="중국 수출규제 민감"),
}


# ── 선물 티커 리스트 (yfinance 수집용) ──
def get_futures_tickers() -> list[str]:
    """yfinance로 수집 가능한 선물 티커 목록 반환"""
    return [c.ticker for c in FUTURES_MASTER.values() if c.ticker is not None]


def get_tickers_by_category(category: str) -> list[str]:
    """특정 카테고리의 yfinance 티커 목록"""
    return [c.ticker for c in FUTURES_MASTER.values()
            if c.category == category and c.ticker is not None]


# ──────────────────────────────────────────
# ETF 마스터
# ──────────────────────────────────────────
@dataclass
class ETFInfo:
    ticker: str
    name: str
    tracking: str   # 추적 대상 설명


ETF_MASTER: dict[str, ETFInfo] = {
    "DBC":  ETFInfo("DBC",  "Invesco DB Commodity",                    "원자재 종합 인덱스"),
    "USO":  ETFInfo("USO",  "US Oil Fund",                             "WTI 원유"),
    "GLD":  ETFInfo("GLD",  "SPDR Gold",                               "금"),
    "COPX": ETFInfo("COPX", "Global X Copper Miners",                  "구리 채굴주"),
    "LIT":  ETFInfo("LIT",  "Global X Lithium & Battery Tech",         "리튬·배터리 밸류체인"),
    "REMX": ETFInfo("REMX", "VanEck Rare Earth/Strategic Metals",      "희토류·전략광물"),
    "BATT": ETFInfo("BATT", "Amplify Lithium & Battery Tech",          "배터리 기술주"),
    "PICK": ETFInfo("PICK", "iShares MSCI Global Metals & Mining",     "글로벌 광산주"),
}

ETF_TICKERS = list(ETF_MASTER.keys())


# ──────────────────────────────────────────
# KRX 관련주 (고정 시드)
# ──────────────────────────────────────────
@dataclass
class KRXStock:
    code: str       # 종목코드 (6자리)
    name: str       # 종목명
    theme: str      # 테마


KRX_SEED_STOCKS: list[KRXStock] = [
    # 에너지
    KRXStock("096770", "SK이노베이션",       "에너지"),
    KRXStock("010950", "S-Oil",             "에너지"),
    # 금/귀금속
    KRXStock("058430", "풍산",              "금/귀금속"),
    # 곡물/비료
    KRXStock("006800", "미래생명자원",        "곡물/비료"),
    # 리튬/배터리소재
    KRXStock("373220", "LG에너지솔루션",      "리튬/배터리소재"),
    KRXStock("006400", "삼성SDI",            "리튬/배터리소재"),
    KRXStock("051910", "LG화학",             "리튬/배터리소재"),
    KRXStock("247540", "에코프로비엠",        "리튬/배터리소재"),
    KRXStock("086520", "에코프로",            "리튬/배터리소재"),
    # 희토류/자석
    KRXStock("365270", "제이에스링크",        "희토류/자석"),
    KRXStock("047050", "포스코인터내셔널",     "희토류/자석"),
    # 텅스텐
    KRXStock("014280", "금강공업",            "텅스텐"),
]


def get_krx_tickers_yf() -> list[str]:
    """yfinance 형식 KRX 종목코드 (.KS 접미사)"""
    return [f"{s.code}.KS" for s in KRX_SEED_STOCKS]


# ──────────────────────────────────────────
# FX / 매크로 참조 티커
# ──────────────────────────────────────────
FX_TICKERS = ["USDKRW=X", "DX-Y.NYB"]   # 원/달러, 달러인덱스

FRED_SERIES = {
    "us_10y":           "DGS10",        # 미국 10년 국채금리
    "us_2y":            "DGS2",         # 미국 2년 국채금리
    "tips_10y":         "DFII10",       # 10년 TIPS (실질금리)
    "breakeven_10y":    "T10YIE",       # 10년 BEI (인플레 기대)
    "fedfunds":         "FEDFUNDS",     # 기준금리
    "cpi":              "CPIAUCSL",     # CPI
    "pce":              "PCE",          # PCE
    "ism_mfg":          "MANEMP",       # ISM 제조업 고용 (proxy)
}

# EIA API 엔드포인트 매핑
EIA_ENDPOINTS = {
    "crude_inventory":  "petroleum/sum/sndw/data/",
    "product_stocks":   "petroleum/stoc/wstk/data/",
    "crude_production": "petroleum/crd/crpdn/data/",
    "spot_prices":      "petroleum/pri/spt/data/",
    "nat_gas_storage":  "natural-gas/stor/wkly/data/",
    "coal_shipments":   "coal/shipments/data/",
    "steo":             "steo/data/",
}


# ──────────────────────────────────────────
# 기술적 분석 대상
# ──────────────────────────────────────────
TECHNICAL_TARGETS = {
    "WTI":    "CL=F",
    "GOLD":   "GC=F",
    "COPPER": "HG=F",
    "CORN":   "ZC=F",
}


# ──────────────────────────────────────────
# 뉴스 RSS 피드
# ──────────────────────────────────────────
RSS_FEEDS = {
    "reuters_commodities":
        "https://www.reutersagency.com/feed/?taxonomy=best-sectors&post_type=best&best-sectors=commodities-energy",
    "eia_today":
        "https://www.eia.gov/rss/todayinenergy.xml",
}

# yfinance 뉴스 수집 대상 티커
NEWS_TICKERS = ["CL=F", "GC=F", "HG=F", "ZC=F", "NG=F"]
