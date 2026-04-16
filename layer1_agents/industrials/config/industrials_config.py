"""
layer1_agents/industrials/config/industrials_config.py

산업재 에이전트 설정 — 방산 / 조선 / 기계 / 우주·항공 / 철강 / 원전 인프라 6개 테마
종목, 데이터 소스, 뉴스 키워드, 임계값 통합 관리
"""
from __future__ import annotations

# ══════════════════════════════════════════════
# 1. 테마별 추적 종목
# ══════════════════════════════════════════════

THEMES: dict[str, dict] = {

    # ─────────────────────────────────────────
    # 방산 (Defense)
    # ─────────────────────────────────────────
    "defense": {
        "label":       "방산",
        "label_en":    "Defense",
        "rank":        1,
        "description": "NATO 지출 확대, K-방산 수출, 무인기·미사일 수요 급증",
        "tickers_kr": [
            {"ticker": "012450.KS", "name": "한화에어로스페이스", "segment": "항공엔진·방산"},
            {"ticker": "079550.KS", "name": "LIG넥스원",         "segment": "유도무기·전자전"},
            {"ticker": "064350.KS", "name": "현대로템",           "segment": "전차·철도"},
            {"ticker": "004490.KS", "name": "세계물산",           "segment": "탄약"},
            {"ticker": "015750.KS", "name": "성우하이텍",         "segment": "군용차량"},
            {"ticker": "002030.KS", "name": "아세아시멘트",        "segment": "방산소재"},
            {"ticker": "000440.KS", "name": "한화",               "segment": "화약·방산그룹"},
        ],
        "tickers_us": [
            {"ticker": "LMT",  "name": "Lockheed Martin",      "segment": "전투기·미사일"},
            {"ticker": "RTX",  "name": "RTX Corp",              "segment": "패트리엇·제트엔진"},
            {"ticker": "NOC",  "name": "Northrop Grumman",      "segment": "폭격기·사이버"},
            {"ticker": "GD",   "name": "General Dynamics",      "segment": "전투함·IT"},
            {"ticker": "BA",   "name": "Boeing",                "segment": "군용기·우주"},
            {"ticker": "HII",  "name": "Huntington Ingalls",    "segment": "항공모함·잠수함"},
            {"ticker": "LDOS", "name": "Leidos Holdings",       "segment": "방산IT·정보"},
            {"ticker": "ITA",  "name": "방산 ETF (iShares)",    "segment": "ETF"},
            {"ticker": "XAR",  "name": "방산 ETF (SPDR)",       "segment": "ETF"},
        ],
        "tickers_eu": [
            {"ticker": "RHEINMETALL.DE", "name": "라인메탈 (독)",    "segment": "탄약·차량"},
            {"ticker": "SAAB-B.ST",      "name": "SAAB (스웨덴)",    "segment": "그리펜·레이더"},
            {"ticker": "AIR.PA",         "name": "에어버스 (프)",     "segment": "군용기·우주"},
        ],
        "keywords": [
            "defense budget", "NATO spending", "defense contract", "weapon order",
            "military spending", "K-defense export", "방산 수출", "방위비",
            "무기 수주", "K9 자주포", "천궁 미사일", "레드백 장갑차",
            "F-35", "drone warfare", "UAV military", "미사일 방어",
            "Poland defense", "Romania defense", "Australia defense",
        ],
    },

    # ─────────────────────────────────────────
    # 조선 (Shipbuilding)
    # ─────────────────────────────────────────
    "shipbuilding": {
        "label":       "조선",
        "label_en":    "Shipbuilding",
        "rank":        2,
        "description": "LNG선 슈퍼사이클, 친환경 선박, 해군함정 수주 호황",
        "tickers_kr": [
            {"ticker": "009540.KS", "name": "HD한국조선해양",    "segment": "LNG·VLCC"},
            {"ticker": "010140.KS", "name": "삼성중공업",         "segment": "LNG·드릴십"},
            {"ticker": "042660.KS", "name": "한화오션",           "segment": "잠수함·LNG"},
            {"ticker": "329180.KS", "name": "HD현대중공업",       "segment": "선박엔진·군함"},
            {"ticker": "267250.KS", "name": "HD현대",             "segment": "조선그룹 지주"},
        ],
        "tickers_us": [
            {"ticker": "HII",   "name": "Huntington Ingalls",  "segment": "항모·잠수함 (미해군)"},
            {"ticker": "GD",    "name": "General Dynamics",    "segment": "핵잠수함 (버지니아급)"},
            {"ticker": "BDRY",  "name": "건화물 운임 ETF",      "segment": "운임 지표"},
            {"ticker": "ZIM",   "name": "ZIM Integrated",      "segment": "컨테이너 해운"},
        ],
        "tickers_intl": [
            {"ticker": "9104.T",  "name": "MOL (일본)",        "segment": "LNG 해운"},
            {"ticker": "2866.HK", "name": "중국중공 (홍콩)",   "segment": "중국조선"},
        ],
        "keywords": [
            "shipbuilding order", "LNG carrier", "LNG ship order",
            "조선 수주", "LNG선", "초대형컨테이너선", "암모니아선",
            "green ship", "methanol ship", "dual fuel",
            "Clarkson shipbuilding", "클락슨 수주잔량",
            "naval vessel", "submarine", "destroyer", "잠수함 수주",
            "Korean shipyard", "HD Hyundai Heavy", "Samsung Heavy Industries",
        ],
    },

    # ─────────────────────────────────────────
    # 우주·항공 (Space & Aerospace)
    # ─────────────────────────────────────────
    "aerospace": {
        "label":       "우주·항공",
        "label_en":    "Aerospace & Space",
        "rank":        3,
        "description": "상업 우주, 군사 위성, 발사체, SAR 위성, AAM(도심항공) 테마",
        "tickers_kr": [
            {"ticker": "047810.KS", "name": "한국항공우주(KAI)",  "segment": "FA-50·헬기·위성"},
            {"ticker": "012450.KS", "name": "한화에어로스페이스", "segment": "누리호 엔진·위성"},
            {"ticker": "272210.KS", "name": "한화시스템",         "segment": "SAR위성·통신위성"},
            {"ticker": "087010.KS", "name": "쎄트렉아이",         "segment": "위성본체 제작"},
            {"ticker": "079550.KS", "name": "LIG넥스원",          "segment": "위성통신·레이더"},
        ],
        "tickers_us": [
            {"ticker": "BA",   "name": "Boeing",             "segment": "스타라이너·군용기"},
            {"ticker": "LMT",  "name": "Lockheed Martin",   "segment": "우주시스템"},
            {"ticker": "SPCE", "name": "Virgin Galactic",   "segment": "우주관광"},
            {"ticker": "RKLB", "name": "Rocket Lab",        "segment": "소형발사체"},
            {"ticker": "ASTS", "name": "AST SpaceMobile",   "segment": "저궤도 위성통신"},
            {"ticker": "KTOS", "name": "Kratos Defense",    "segment": "군용드론·위성"},
            {"ticker": "JOBY", "name": "Joby Aviation",     "segment": "AAM 도심항공"},
            {"ticker": "ACHR", "name": "Archer Aviation",   "segment": "AAM 전기항공기"},
        ],
        "keywords": [
            "space launch", "satellite", "SpaceX", "Starlink",
            "우주 발사체", "누리호", "한국형위성", "SAR위성",
            "low earth orbit", "LEO constellation", "commercial space",
            "NASA contract", "space force", "군사위성",
            "AAM", "eVTOL", "도심항공모빌리티", "air taxi",
            "reusable rocket", "재사용 발사체",
        ],
    },

    # ─────────────────────────────────────────
    # 산업기계 (Industrial Machinery)
    # ─────────────────────────────────────────
    "machinery": {
        "label":       "산업기계",
        "label_en":    "Industrial Machinery",
        "rank":        4,
        "description": "건설장비, 산업로봇, 공작기계, 에너지기계 수요 사이클",
        "tickers_kr": [
            {"ticker": "034020.KS", "name": "두산에너빌리티",  "segment": "원전·가스터빈·풍력"},
            {"ticker": "042670.KS", "name": "HD현대인프라코어", "segment": "건설기계·엔진"},
            {"ticker": "082740.KS", "name": "한화엔진",        "segment": "선박엔진·발전기"},
            {"ticker": "241560.KS", "name": "두산밥캣",        "segment": "소형건설기계"},
            {"ticker": "298040.KS", "name": "효성중공업",      "segment": "변압기·전력기기"},
            {"ticker": "012800.KS", "name": "위메이드",        "segment": "산업자동화"},
            {"ticker": "000670.KS", "name": "영풍",           "segment": "산업기계소재"},
        ],
        "tickers_us": [
            {"ticker": "CAT",  "name": "Caterpillar",     "segment": "건설·광산장비"},
            {"ticker": "DE",   "name": "Deere & Co",      "segment": "농업·건설기계"},
            {"ticker": "EMR",  "name": "Emerson Electric", "segment": "산업자동화"},
            {"ticker": "ROK",  "name": "Rockwell Automation", "segment": "공장자동화"},
            {"ticker": "XLI",  "name": "산업재 ETF (SPDR)", "segment": "ETF"},
        ],
        "tickers_intl": [
            {"ticker": "6301.T", "name": "고마츠 (일)",      "segment": "건설·광산기계"},
            {"ticker": "VOLV-B.ST", "name": "볼보 (스웨덴)",  "segment": "트럭·건설기계"},
            {"ticker": "ABB.ST",  "name": "ABB (스위스)",    "segment": "산업로봇·전력"},
        ],
        "keywords": [
            "construction equipment", "industrial machinery", "automation",
            "건설기계 수주", "공작기계 수주", "산업로봇", "스마트팩토리",
            "CAT earnings", "Deere earnings", "ISM manufacturing",
            "제조업 PMI", "설비투자", "capex",
            "reshoring", "onshoring", "factory investment",
            "두산에너빌리티 수주", "두산밥캣", "HD현대인프라",
        ],
    },

    # ─────────────────────────────────────────
    # 철강·소재 (Steel & Materials)
    # ─────────────────────────────────────────
    "steel": {
        "label":       "철강·소재",
        "label_en":    "Steel & Materials",
        "rank":        5,
        "description": "인프라 투자, 친환경 철강(그린스틸), 수소환원제철 전환",
        "tickers_kr": [
            {"ticker": "005490.KS", "name": "POSCO홀딩스",  "segment": "철강·이차전지소재"},
            {"ticker": "004020.KS", "name": "현대제철",     "segment": "고로·전기로"},
            {"ticker": "001230.KS", "name": "동국제강",     "segment": "전기로·컬러강판"},
            {"ticker": "058430.KS", "name": "포스코스틸리온", "segment": "스테인리스"},
        ],
        "tickers_us": [
            {"ticker": "NUE",  "name": "Nucor Corp",        "segment": "미국 전기로 1위"},
            {"ticker": "STLD", "name": "Steel Dynamics",    "segment": "미국 전기로"},
            {"ticker": "CLF",  "name": "Cleveland-Cliffs",  "segment": "고로·자동차강판"},
            {"ticker": "SLX",  "name": "철강 ETF (VanEck)",  "segment": "ETF"},
            {"ticker": "MT",   "name": "ArcelorMittal",     "segment": "글로벌 최대 철강"},
        ],
        "tickers_intl": [
            {"ticker": "5401.T", "name": "신일본제철 (일)", "segment": "자동차·조선용강"},
            {"ticker": "SAIL.NS","name": "SAIL (인도)",    "segment": "인도 국영철강"},
        ],
        "keywords": [
            "steel price", "iron ore", "coking coal", "hot rolled coil",
            "철강 가격", "철광석", "철강 수요", "그린스틸",
            "green steel", "hydrogen steel", "수소환원제철",
            "POSCO earnings", "steel tariff", "Section 232",
            "인프라 투자", "IRA steel", "Inflation Reduction Act",
            "전기로", "electric arc furnace", "scrap metal",
        ],
    },

    # ─────────────────────────────────────────
    # 원전·에너지 인프라 (Nuclear & Energy Infra)
    # ─────────────────────────────────────────
    "nuclear_energy": {
        "label":       "원전·에너지인프라",
        "label_en":    "Nuclear & Energy Infrastructure",
        "rank":        6,
        "description": "AI 데이터센터 전력 수요 폭증, SMR, 원전 르네상스, 전력망 투자",
        "tickers_kr": [
            {"ticker": "034020.KS", "name": "두산에너빌리티",  "segment": "원전기기·SMR"},
            {"ticker": "051900.KS", "name": "한전KPS",        "segment": "원전정비"},
            {"ticker": "130660.KS", "name": "한전기술",        "segment": "원전설계"},
            {"ticker": "298040.KS", "name": "효성중공업",      "segment": "변압기·전력기기"},
            {"ticker": "017800.KS", "name": "현대엘리베이터",  "segment": "전력인프라"},
            {"ticker": "036830.KS", "name": "솔브레인홀딩스",  "segment": "핵연료"},
            {"ticker": "115390.KS", "name": "락앤락",         "segment": "원전소재"},
        ],
        "tickers_us": [
            {"ticker": "CEG",  "name": "Constellation Energy", "segment": "원전 운영 최대"},
            {"ticker": "VST",  "name": "Vistra Energy",        "segment": "원전·전력"},
            {"ticker": "NRG",  "name": "NRG Energy",           "segment": "전력 유틸리티"},
            {"ticker": "SMR",  "name": "NuScale Power",        "segment": "SMR 선도"},
            {"ticker": "OKLO", "name": "Oklo",                 "segment": "소형원자로"},
            {"ticker": "BWX",  "name": "BWX Technologies",     "segment": "해군원자로·SMR"},
            {"ticker": "LEU",  "name": "Centrus Energy",       "segment": "핵연료 농축"},
            {"ticker": "CCJ",  "name": "Cameco",               "segment": "우라늄 채굴"},
            {"ticker": "URA",  "name": "우라늄 ETF (Global X)", "segment": "ETF"},
        ],
        "keywords": [
            "nuclear power", "SMR", "small modular reactor",
            "원전 수주", "원전 수출", "체코 원전", "폴란드 원전",
            "데이터센터 전력", "AI power demand", "nuclear renaissance",
            "uranium price", "우라늄 가격", "핵연료",
            "transmission grid", "전력망 투자", "transformer shortage",
            "CEG earnings", "두산에너빌리티 수주",
        ],
    },
}

# ══════════════════════════════════════════════
# 2. 테마별 한국 섹터 ETF / 지수
# ══════════════════════════════════════════════

KRX_SECTOR_INDICES = {
    "defense_index":     "KRX 방산",     # KRX 방산 지수
    "shipbuilding_etf":  "조선업 ETF",
    "steel_index":       "KOSPI 철강",
    "machinery_index":   "KOSPI 기계",
}

# ══════════════════════════════════════════════
# 3. yfinance 수집 설정
# ══════════════════════════════════════════════

# 섹터 벤치마크 (전체 산업재 흐름)
SECTOR_BENCHMARKS = [
    {"ticker": "XLI",    "name": "미국 산업재 ETF (SPDR)"},
    {"ticker": "VIS",    "name": "미국 산업재 ETF (Vanguard)"},
    {"ticker": "EWY",    "name": "한국 대표 ETF"},
    {"ticker": "KODEX200","name": "KOSPI 200 (추적용)"},
]

# 글로벌 지표 (PMI 연동 자산)
GLOBAL_INDICATORS = [
    {"ticker": "DJI",   "name": "다우존스 (산업재 비중 높음)"},
    {"ticker": "^GSPC", "name": "S&P500"},
    {"ticker": "^KS11", "name": "KOSPI"},
    {"ticker": "CL=F",  "name": "WTI 원유 (기계·조선 원가)"},
    {"ticker": "HG=F",  "name": "구리 선물 (산업경기 선행)"},
    {"ticker": "^TNX",  "name": "미국 10년물 (할인율)"},
]

# yfinance 수집 기간 설정
YF_PERIOD_MAP = {
    "daily":   {"period": "10d",  "interval": "1d"},
    "weekly":  {"period": "3mo",  "interval": "1d"},
    "monthly": {"period": "1y",   "interval": "1wk"},
}

# ══════════════════════════════════════════════
# 4. 뉴스 피드 (산업재 특화)
# ══════════════════════════════════════════════

NEWS_FEEDS = [
    # 국제 경제·산업
    {"name": "Reuters Business",      "url": "https://feeds.reuters.com/reuters/businessNews"},
    {"name": "Bloomberg Industry",     "url": "https://feeds.bloomberg.com/industries/news.rss"},
    {"name": "Defense News",           "url": "https://www.defensenews.com/arc/outboundfeeds/rss/"},
    {"name": "Breaking Defense",       "url": "https://breakingdefense.com/feed/"},
    {"name": "Janes Defence",          "url": "https://www.janes.com/feeds/news"},
    # 조선·해운
    {"name": "TradeWinds",             "url": "https://www.tradewindsnews.com/rss"},
    {"name": "Lloyd's List",           "url": "https://lloydslist.maritimeintelligence.informa.com/rss"},
    # 우주·항공
    {"name": "SpaceNews",              "url": "https://spacenews.com/feed/"},
    {"name": "Aviation Week",          "url": "https://aviationweek.com/rss.xml"},
    # 국내
    {"name": "연합뉴스 경제",           "url": "https://www.yna.co.kr/rss/economy.xml"},
    {"name": "한국경제",                "url": "https://www.hankyung.com/feed/economy"},
    {"name": "매일경제",                "url": "https://www.mk.co.kr/rss/30100041/"},
    {"name": "조선비즈",                "url": "https://biz.chosun.com/rss/feed/"},
    # 에너지·원전
    {"name": "World Nuclear News",     "url": "https://www.world-nuclear-news.org/rss"},
    {"name": "Nuclear Engineering Int","url": "https://www.neimagazine.com/rss"},
]

# 뉴스 관련성 판별 키워드
NEWS_RELEVANCE_KEYWORDS = [
    # 방산
    "defense", "weapon", "missile", "military", "NATO", "방산", "무기", "군사",
    "arms", "combat", "fighter jet", "submarine", "destroyer", "방위", "수주",
    # 조선
    "shipbuilding", "LNG carrier", "container ship", "조선", "선박", "수주",
    "Clarkson", "클락슨", "조선소", "해운", "shipyard",
    # 우주
    "space", "satellite", "rocket", "launch", "orbit", "우주", "위성", "발사체",
    "SpaceX", "NASA", "ESA", "JAXA",
    # 기계
    "machinery", "construction equipment", "automation", "robot", "turbine",
    "기계", "건설장비", "자동화", "터빈", "compressor",
    # 철강
    "steel", "iron ore", "coking coal", "blast furnace", "철강", "철광석",
    # 원전
    "nuclear", "uranium", "SMR", "reactor", "원전", "우라늄", "핵연료",
    # 공통 트리거
    "order", "contract", "capex", "earnings", "guidance",
    "수주", "계약", "실적", "전망",
]

# ══════════════════════════════════════════════
# 5. 핵심 수주·지표 임계값
# ══════════════════════════════════════════════

THRESHOLDS = {
    # 주가 변동 트리거 (일간 %)
    "stock_surge_pct":   3.0,    # 급등 기준
    "stock_drop_pct":   -3.0,    # 급락 기준
    "sector_move_pct":   2.0,    # 섹터 전반 움직임

    # PMI 기준선
    "pmi_expansion":    50.0,    # 확장 기준
    "pmi_strong":       53.0,    # 강한 확장

    # 원자재 (기계·조선 원가)
    "copper_surge_pct":  2.0,    # 구리 2% 급등
    "oil_impact_pct":    3.0,    # 원유 3% 이상 변동

    # 수주 관련
    "large_order_bn_usd": 1.0,   # 대형 수주 기준 (10억 달러 이상)
}

# ══════════════════════════════════════════════
# 6. FRED 시리즈 (산업재 연관 거시지표)
# ══════════════════════════════════════════════

FRED_SERIES = {
    "ism_pmi":            "MANEMP",      # 미국 제조업 고용지수
    "industrial_prod":    "INDPRO",      # 산업생산지수
    "capacity_util":      "TCU",         # 설비가동률
    "defense_spending":   "FDEFX",       # 미국 연방 국방지출
    "new_orders_cap_goods": "NEWORDER",  # 자본재 신규수주
    "durable_goods":      "DGORDER",     # 내구재 수주
    "manufacturing_pmi":  "MANEMP",      # 제조업 PMI 대용
}

# ══════════════════════════════════════════════
# 7. 조선 클락슨 데이터 URL
# ══════════════════════════════════════════════

CLARKSON_URLS = {
    "order_book":   "https://sin.clarksons.net/",        # 수주잔량 (로그인 필요)
    "newbuilding":  "https://www.clarksons.net/",
}

# ══════════════════════════════════════════════
# 8. 모든 주요 티커 flat list (yfinance 수집용)
# ══════════════════════════════════════════════

def get_all_tickers() -> list[str]:
    """모든 테마의 티커를 중복 제거 후 반환"""
    seen: set[str] = set()
    result: list[str] = []
    for theme_data in THEMES.values():
        for key in ("tickers_kr", "tickers_us", "tickers_eu", "tickers_intl"):
            for item in theme_data.get(key, []):
                t = item["ticker"]
                if t not in seen:
                    seen.add(t)
                    result.append(t)
    # 벤치마크
    for b in SECTOR_BENCHMARKS:
        if b["ticker"] not in seen:
            seen.add(b["ticker"])
            result.append(b["ticker"])
    for g in GLOBAL_INDICATORS:
        if g["ticker"] not in seen:
            seen.add(g["ticker"])
            result.append(g["ticker"])
    return result


def get_ticker_meta() -> dict[str, dict]:
    """ticker → {name, segment, theme} 매핑 반환"""
    meta: dict[str, dict] = {}
    for theme_id, theme_data in THEMES.items():
        for key in ("tickers_kr", "tickers_us", "tickers_eu", "tickers_intl"):
            for item in theme_data.get(key, []):
                meta[item["ticker"]] = {
                    "name":    item["name"],
                    "segment": item.get("segment", ""),
                    "theme":   theme_id,
                    "theme_label": theme_data["label"],
                }
    return meta
