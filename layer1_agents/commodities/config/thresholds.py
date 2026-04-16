"""
이벤트 트리거 조건 + 알림 기준치
프롬프트#2 (EVENT_DEEP_DIVE) 자동 트리거 판정에 사용
"""

# ──────────────────────────────────────────
# 정기 이벤트 트리거 (발표일 자동 트리거)
# ──────────────────────────────────────────
EVENT_TRIGGERS: dict[str, bool] = {
    "eia_inventory":    True,   # EIA 주간 원유재고 (매주 수요일)
    "eia_nat_gas":      True,   # EIA 천연가스 저장 (매주 목요일)
    "opec_meeting":     True,   # OPEC+ 회의일
    "wasde_report":     True,   # USDA WASDE (매월 ~10일)
}

# ──────────────────────────────────────────
# 가격 급등락 트리거 (일간 변동 ±% 이상 시)
# ──────────────────────────────────────────
PRICE_SPIKE_THRESHOLDS: dict[str, float] = {
    "energy":             5.0,
    "precious_metals":    3.0,
    "industrial_metals":  4.0,
    "agriculture":        4.0,
    "strategic_minerals": 6.0,  # 전략광물은 변동성 커서 기준 완화
}

# ──────────────────────────────────────────
# 뉴스 키워드 트리거
# ──────────────────────────────────────────
NEWS_KEYWORD_TRIGGERS: dict[str, bool] = {
    "china_export_control": True,   # 중국 수출규제 뉴스 감지 시
    "opec_cut_extend":      True,   # OPEC 감산 연장/해제 뉴스
    "hurricane_gulf":       True,   # 멕시코만 허리케인 (정유시설 영향)
}

# 뉴스 키워드 패턴 (정규식)
NEWS_KEYWORD_PATTERNS: dict[str, list[str]] = {
    "china_export_control": [
        r"china.*export.*control",
        r"china.*ban.*export",
        r"china.*restrict.*rare\s*earth",
        r"china.*restrict.*tungsten",
        r"china.*restrict.*lithium",
        r"중국.*수출.*규제",
        r"중국.*수출.*금지",
    ],
    "opec_cut_extend": [
        r"opec.*cut.*extend",
        r"opec.*reduce.*production",
        r"opec.*감산",
        r"opec.*증산",
    ],
    "hurricane_gulf": [
        r"hurricane.*gulf",
        r"tropical.*storm.*gulf",
        r"hurricane.*mexico",
        r"허리케인.*멕시코",
    ],
}

# ──────────────────────────────────────────
# EIA 원유재고 서프라이즈 기준 (백만 배럴 단위)
# ──────────────────────────────────────────
EIA_SURPRISE_THRESHOLDS: dict[str, float] = {
    "big_beat":    -5.0,    # 예상 대비 500만배럴 이상 감소 = 강세
    "small_beat":  -2.0,
    "inline":       1.5,    # ±150만배럴 이내 = 예상 부합
    "small_miss":   2.0,
    "big_miss":     5.0,    # 예상 대비 500만배럴 이상 증가 = 약세
}


def classify_eia_surprise(actual_change: float, expected_change: float) -> str:
    """EIA 재고 서프라이즈 분류"""
    diff = actual_change - expected_change
    if diff <= EIA_SURPRISE_THRESHOLDS["big_beat"]:
        return "big_beat"
    elif diff <= EIA_SURPRISE_THRESHOLDS["small_beat"]:
        return "small_beat"
    elif abs(diff) <= EIA_SURPRISE_THRESHOLDS["inline"]:
        return "inline"
    elif diff >= EIA_SURPRISE_THRESHOLDS["big_miss"]:
        return "big_miss"
    else:
        return "small_miss"


def check_price_spike(category: str, change_pct: float) -> bool:
    """가격 급등락 트리거 체크"""
    threshold = PRICE_SPIKE_THRESHOLDS.get(category, 5.0)
    return abs(change_pct) >= threshold


# ──────────────────────────────────────────
# WASDE 발표 일정 (2026년)
# ──────────────────────────────────────────
WASDE_DATES_2026 = [
    "2026-01-12", "2026-02-10", "2026-03-10", "2026-04-09",
    "2026-05-12", "2026-06-11", "2026-07-10", "2026-08-12",
    "2026-09-11", "2026-10-09", "2026-11-10", "2026-12-10",
]
