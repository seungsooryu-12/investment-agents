"""
layer1_agents/geopolitics/config/geo_config.py
지정학 에이전트 설정 — 모니터링 지역, 주요 이슈, 연관 자산
"""
from __future__ import annotations

# ──────────────────────────────────────────────
# 모니터링 지역 및 핵심 토픽
# ──────────────────────────────────────────────

REGIONS = {
    # ── 기존 5개 ──
    "us_china": {
        "label": "미중관계",
        "rank": 1,
        "keywords": [
            "US China trade", "US China tariff", "China sanctions",
            "미중 무역", "반도체 규제", "중국 수출 통제",
            "Taiwan strait", "South China Sea",
        ],
    },
    "taiwan": {
        "label": "대만",
        "rank": 2,
        "keywords": [
            "Taiwan military", "Taiwan strait", "PLA exercises",
            "Taiwan independence", "TSMC Taiwan", "대만 해협",
        ],
    },
    "middle_east": {
        "label": "중동·이스라엘",
        "rank": 3,
        "keywords": [
            "Iran nuclear", "Israel Gaza", "Houthi Red Sea",
            "Saudi oil", "OPEC geopolitics", "Strait of Hormuz",
            "중동 분쟁", "이란 핵",
        ],
    },
    "korean_peninsula": {
        "label": "한반도",
        "rank": 4,
        "keywords": [
            "North Korea missile", "DPRK nuclear", "Korea sanctions",
            "한반도 긴장", "북한 도발", "남북관계",
            "Korea US alliance",
        ],
    },
    "russia_ukraine": {
        "label": "러시아·우크라이나",
        "rank": 5,
        "keywords": [
            "Russia Ukraine war", "Ukraine ceasefire", "Russia sanctions",
            "NATO expansion", "Russia energy", "우크라이나 전쟁",
        ],
    },
    # ── 추가 5개 ──
    "sudan": {
        "label": "수단 내전",
        "rank": 6,
        "keywords": [
            "Sudan civil war", "Sudan RSF", "Sudan SAF",
            "Darfur conflict", "Sudan humanitarian",
            "수단 내전", "다르푸르",
        ],
    },
    "myanmar": {
        "label": "미얀마 내전",
        "rank": 7,
        "keywords": [
            "Myanmar civil war", "Myanmar junta", "Myanmar SAC",
            "Arakan Army", "NUG Myanmar", "Myanmar conflict",
            "미얀마 내전", "미얀마 군부",
        ],
    },
    "sahel": {
        "label": "사헬·서아프리카",
        "rank": 8,
        "keywords": [
            "Sahel conflict", "Mali coup", "Burkina Faso", "Niger coup",
            "JNIM jihadist", "AES alliance", "Wagner Africa",
            "사헬 분쟁", "서아프리카",
        ],
    },
    "syria_levant": {
        "label": "시리아·레반트",
        "rank": 9,
        "keywords": [
            "Syria HTS", "Syria reconstruction", "Assad collapse",
            "Lebanon ceasefire", "Hezbollah Lebanon",
            "시리아 재건", "레반트",
        ],
    },
    "ethiopia": {
        "label": "에티오피아·동아프리카",
        "rank": 10,
        "keywords": [
            "Ethiopia conflict", "Tigray", "Amhara FANO",
            "GERD Nile dam", "Horn of Africa", "Ethiopia debt",
            "에티오피아 분쟁", "나일강",
        ],
    },
}

# ──────────────────────────────────────────────
# GDELT API 설정
# ──────────────────────────────────────────────

GDELT_API_BASE = "https://api.gdeltproject.org/api/v2"
GDELT_DOC_API  = f"{GDELT_API_BASE}/doc/doc"
GDELT_GEO_API  = f"{GDELT_API_BASE}/geo/geo"

# GDELT 지정학 검색 키워드
GDELT_QUERY_TERMS = [
    '"US China" sanctions OR tariff OR military',
    '"Taiwan strait" OR "Taiwan military"',
    '"North Korea" missile OR nuclear',
    '"Middle East" war OR conflict OR oil',
    '"Russia Ukraine" war OR ceasefire',
]

# ──────────────────────────────────────────────
# RSS 뉴스 피드 (지정학 전문)
# ──────────────────────────────────────────────

NEWS_FEEDS = [
    # 국제
    {"name": "Reuters World",       "url": "https://feeds.reuters.com/reuters/worldNews"},
    {"name": "BBC World",           "url": "http://feeds.bbci.co.uk/news/world/rss.xml"},
    {"name": "AP Top News",         "url": "https://feeds.apnews.com/apnews/topnews"},
    # 지정학 전문
    {"name": "Council on Foreign Relations", "url": "https://www.cfr.org/rss.xml"},
    # 아시아
    {"name": "South China Morning Post Asia", "url": "https://www.scmp.com/rss/5/feed"},
    {"name": "Nikkei Asia",         "url": "https://asia.nikkei.com/rss/feed/nar"},
    # 중동
    {"name": "Al Jazeera",          "url": "https://www.aljazeera.com/xml/rss/all.xml"},
    # 에너지/자원 (지정학 연계)
    {"name": "OilPrice News",       "url": "https://oilprice.com/rss/geopolitics"},
]

# 지정학 관련 필터 키워드 (뉴스 관련성 판별)
GEO_KEYWORDS = [
    "war", "conflict", "sanction", "missile", "nuclear", "military",
    "tension", "ceasefire", "invasion", "attack", "strike",
    "alliance", "treaty", "embargo", "tariff", "blockade",
    "지정학", "제재", "미사일", "전쟁", "분쟁", "긴장",
    "Taiwan", "Korea", "China", "Russia", "Iran", "Israel",
    "Hamas", "Houthi", "DPRK", "NATO", "OPEC",
    # 해협 관련
    "strait", "chokepoint", "shipping lane", "Red Sea", "Hormuz",
    "Malacca", "Bosphorus", "South China Sea", "tanker", "blockade",
    "해협", "물류", "해상 운임", "홍해", "수에즈",
    # 분쟁 확장
    "Sudan", "Myanmar", "Sahel", "Mali", "Syria", "Ethiopia",
    "RSF", "SAC", "HTS", "JNIM", "Tigray", "Amhara",
]

# ──────────────────────────────────────────────
# 지정학 위험 연관 자산 (yfinance)
# ──────────────────────────────────────────────

RISK_ASSETS = {
    # 안전자산
    "safe_haven": [
        {"ticker": "GLD",   "name": "금 ETF (SPDR Gold)",      "category": "safe_haven"},
        {"ticker": "GC=F",  "name": "금 선물",                  "category": "safe_haven"},
        {"ticker": "TLT",   "name": "미국 장기국채 ETF",         "category": "safe_haven"},
        {"ticker": "^TNX",  "name": "미국 10년물 국채금리",      "category": "safe_haven"},
        {"ticker": "JYEN",  "name": "일본 엔화 ETF",             "category": "safe_haven"},
    ],
    # 에너지 (중동 리스크)
    "energy": [
        {"ticker": "CL=F",  "name": "WTI 원유 선물",             "category": "energy"},
        {"ticker": "USO",   "name": "원유 ETF",                  "category": "energy"},
        {"ticker": "BZ=F",  "name": "브렌트유 선물",              "category": "energy"},
    ],
    # 방산 (지정학 긴장 수혜)
    "defense": [
        {"ticker": "ITA",   "name": "방산 ETF (iShares)",         "category": "defense"},
        {"ticker": "XAR",   "name": "방산 ETF (SPDR)",            "category": "defense"},
        {"ticker": "LMT",   "name": "Lockheed Martin",            "category": "defense"},
        {"ticker": "RTX",   "name": "Raytheon Technologies",       "category": "defense"},
        {"ticker": "NOC",   "name": "Northrop Grumman",           "category": "defense"},
    ],
    # 아시아 지역 ETF
    "asia": [
        {"ticker": "EWY",   "name": "한국 ETF (iShares MSCI Korea)", "category": "asia"},
        {"ticker": "EWT",   "name": "대만 ETF (iShares MSCI Taiwan)", "category": "asia"},
        {"ticker": "MCHI",  "name": "중국 ETF (iShares MSCI China)", "category": "asia"},
        {"ticker": "TSM",   "name": "TSMC",                        "category": "asia"},
    ],
    # 변동성
    "volatility": [
        {"ticker": "^VIX",  "name": "VIX 공포지수",               "category": "volatility"},
        {"ticker": "UVXY",  "name": "VIX 레버리지 ETF",            "category": "volatility"},
    ],
    # 해운 (해협 리스크 연계)
    "shipping": [
        {"ticker": "BDRY",  "name": "건화물 운임 ETF (Breakwave)",  "category": "shipping"},
        {"ticker": "ZIM",   "name": "ZIM 컨테이너 해운",            "category": "shipping"},
        {"ticker": "MATX",  "name": "Matson 해운",                 "category": "shipping"},
    ],
}

# 모든 티커를 flat list로
ALL_TICKERS = [
    asset["ticker"]
    for category in RISK_ASSETS.values()
    for asset in category
]

# ──────────────────────────────────────────────
# 주요 해협 (글로벌 물류 초크포인트)
# ──────────────────────────────────────────────

STRAITS = {
    "hormuz": {
        "label": "호르무즈 해협",
        "volume": "전 세계 석유 20% (21M bbl/일)",
        "risk_level_baseline": 8,
        "primary_threat": "이란 봉쇄 위협, 미-이란 긴장",
        "korea_impact": "한국 원유 수입 70%+ 통과, 에너지 가격 직격",
        "keywords": [
            "Strait of Hormuz", "Iran blockade", "Iran tanker",
            "Persian Gulf shipping", "호르무즈", "이란 봉쇄",
        ],
    },
    "bab_el_mandeb": {
        "label": "바브엘만데브 해협",
        "volume": "수에즈 경유 물동량 (컨테이너 30%)",
        "risk_level_baseline": 9,
        "primary_threat": "후티 반군 선박 공격, 홍해 우회 운항 급증",
        "korea_impact": "한국-유럽 해상 운임 급등, 납기 지연",
        "keywords": [
            "Bab el-Mandeb", "Houthi Red Sea", "Houthi attack ship",
            "Red Sea shipping", "바브엘만데브", "홍해 후티", "수에즈 우회",
        ],
    },
    "taiwan_strait": {
        "label": "대만 해협",
        "volume": "글로벌 반도체·IT 공급망 핵심",
        "risk_level_baseline": 7,
        "primary_threat": "중국 PLA 군사 훈련, 봉쇄 시나리오",
        "korea_impact": "TSMC·삼성 공급망 충격, 반도체 ETF 급락",
        "keywords": [
            "Taiwan strait", "PLA blockade", "Taiwan military exercise",
            "TSMC supply chain", "대만 해협 봉쇄", "대만 군사",
        ],
    },
    "south_china_sea": {
        "label": "남중국해",
        "volume": "전 세계 해상 무역량 30% ($3.4T/년)",
        "risk_level_baseline": 7,
        "primary_threat": "중국 영유권 주장, 남사·서사군도 분쟁",
        "korea_impact": "한국 수출입 주요 항로, 분쟁 시 우회 비용 급증",
        "keywords": [
            "South China Sea", "Spratly Islands", "Paracel Islands",
            "Philippines China dispute", "남중국해", "남사군도", "서사군도",
        ],
    },
    "malacca": {
        "label": "말라카 해협",
        "volume": "전 세계 물동량 25% (하루 10만 척 통항)",
        "risk_level_baseline": 5,
        "primary_threat": "해적, 충돌 사고, 중국 봉쇄 시나리오",
        "korea_impact": "한국 중동·아프리카 원자재 수입 핵심 경로",
        "keywords": [
            "Strait of Malacca", "Malacca piracy", "Singapore strait",
            "말라카 해협", "말라카 해적",
        ],
    },
    "bosphorus": {
        "label": "보스포러스 해협",
        "volume": "흑해 곡물·에너지 수출 관문",
        "risk_level_baseline": 6,
        "primary_threat": "러-우 전쟁 확전, 터키 통항 제한",
        "korea_impact": "우크라이나 곡물·러시아 에너지 공급망 영향",
        "keywords": [
            "Bosphorus strait", "Black Sea shipping", "Turkey strait",
            "Ukraine grain corridor", "보스포러스", "흑해 곡물", "터키 해협",
        ],
    },
}

# ──────────────────────────────────────────────
# 지정학 리스크 레벨 임계값
# ──────────────────────────────────────────────

RISK_THRESHOLDS = {
    "vix_high":          25.0,   # VIX 이상 상승 → 지정학 리스크 high
    "vix_extreme":       35.0,
    "gold_surge_pct":     1.5,   # 금 1.5% 이상 급등 → 안전자산 수요
    "oil_surge_pct":      3.0,   # 원유 3% 이상 급등 → 공급 리스크
    "defense_surge_pct":  2.0,   # 방산주 2% 이상 급등 → 군사적 긴장
    "kor_drop_pct":      -2.0,   # EWY 2% 이상 하락 → 한국 리스크
    "news_count_high":   10,     # 지정학 뉴스 10건 이상 → 위기 모드
}
