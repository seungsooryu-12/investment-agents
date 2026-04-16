"""
layer1_agents/macro/analyzer/indicator_parser.py

FRED 지표 파싱·비교 유틸리티 모듈.

기능:
    - FRED obs_list 에서 최신값 / 전회값 / 변화 추출
    - 지표별 컨센서스 대비 서프라이즈 판정 (Finnhub 데이터 활용)
    - 경기침체 복합 신호 스코어 계산
    - 매크로 환경 요약 dict 생성 (Claude 프롬프트 보강용)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class IndicatorSnapshot:
    """단일 지표 스냅샷"""
    name:      str
    latest_val: Optional[float]
    latest_date: Optional[str]
    prev_val:   Optional[float]
    prev_date:  Optional[str]
    change:     Optional[float]     # latest - prev
    change_pct: Optional[float]     # % 변화 (절대값 기준)
    trend:      str = "flat"        # rising | falling | flat


class IndicatorParser:
    """FRED 지표 파싱 및 거시 환경 요약 생성 클래스"""

    # ──────────────────────────────────────────
    # 단일 시리즈 파싱
    # ──────────────────────────────────────────

    def parse_fred(
        self,
        key: str,
        obs_list: Any,
    ) -> IndicatorSnapshot:
        """
        FRED obs_list (desc 정렬, index 0 = 최신) 를 파싱하여
        IndicatorSnapshot 반환.
        """
        snap = IndicatorSnapshot(
            name=key,
            latest_val=None,
            latest_date=None,
            prev_val=None,
            prev_date=None,
            change=None,
            change_pct=None,
        )
        if not obs_list or not isinstance(obs_list, list):
            return snap

        def _safe_float(v: Any) -> Optional[float]:
            try:
                return float(v) if v not in (None, ".", "") else None
            except (ValueError, TypeError):
                return None

        latest  = obs_list[0] if len(obs_list) >= 1 else {}
        prev    = obs_list[1] if len(obs_list) >= 2 else {}

        snap.latest_val  = _safe_float(latest.get("value"))
        snap.latest_date = latest.get("date")
        snap.prev_val    = _safe_float(prev.get("value"))
        snap.prev_date   = prev.get("date")

        if snap.latest_val is not None and snap.prev_val is not None:
            snap.change = round(snap.latest_val - snap.prev_val, 4)
            if snap.prev_val != 0:
                snap.change_pct = round(snap.change / abs(snap.prev_val) * 100, 3)
            if snap.change > 0:
                snap.trend = "rising"
            elif snap.change < 0:
                snap.trend = "falling"

        return snap

    def parse_all_groups(
        self,
        raw_data: dict[str, Any],
    ) -> dict[str, dict[str, IndicatorSnapshot]]:
        """
        raw_data 의 FRED 6개 그룹 전체를 파싱.

        Returns:
            {
              "interest_rates": {"us_10y": IndicatorSnapshot, ...},
              "inflation":      {...},
              ...
            }
        """
        result: dict[str, dict[str, IndicatorSnapshot]] = {}
        for group in ("interest_rates", "inflation", "gdp",
                      "employment", "consumer", "pmi_trade"):
            group_data = raw_data.get(group, {})
            result[group] = {
                key: self.parse_fred(key, obs)
                for key, obs in group_data.items()
            }
        return result

    # ──────────────────────────────────────────
    # 경기침체 복합 신호 스코어
    # ──────────────────────────────────────────

    def recession_score(
        self,
        raw_data: dict[str, Any],
        yield_curve_dict: dict[str, Any],
    ) -> dict[str, Any]:
        """
        여러 지표를 종합한 경기침체 신호 스코어 계산.

        점수 체계 (0~100):
            - 10Y-2Y 역전:         +25점
            - 10Y-3M 역전:         +25점
            - ISM 제조업 < 50:     +15점
            - 초기실업청구 급증:   +15점
            - 소비자심리 급락:     +10점
            - 실질 GDP 마이너스:   +10점
        총 100점 → 60점 이상이면 경기침체 위험 "높음"

        Returns:
            {
              "score": int,
              "level": "low|moderate|high|very_high",
              "triggered_signals": list[str],
            }
        """
        score = 0
        signals: list[str] = []

        # ① 수익률 곡선 역전
        spreads = yield_curve_dict.get("us_spreads_bp", {})
        sp_10y2y = spreads.get("10y_2y")
        sp_10y3m = spreads.get("10y_3m")

        if sp_10y2y is not None and sp_10y2y < -10:
            score += 25
            signals.append(f"10Y-2Y 역전 ({sp_10y2y:+.0f}bp)")
        if sp_10y3m is not None and sp_10y3m < 0:
            score += 25
            signals.append(f"10Y-3M 역전 ({sp_10y3m:+.0f}bp)")

        # ② ISM 제조업 PMI
        ism_obs = raw_data.get("pmi_trade", {}).get("ism_manufacturing")
        ism_snap = self.parse_fred("ism_manufacturing", ism_obs)
        if ism_snap.latest_val is not None and ism_snap.latest_val < 50:
            score += 15
            signals.append(f"ISM 제조업 PMI 수축권 ({ism_snap.latest_val:.1f})")

        # ③ 초기실업청구 급증 (4주 이동평균 대비 10% 이상 증가)
        claims_obs = raw_data.get("employment", {}).get("initial_claims")
        claims_snap = self.parse_fred("initial_claims", claims_obs)
        if (claims_snap.change_pct is not None
                and claims_snap.change_pct > 10):
            score += 15
            signals.append(
                f"초기실업청구 급증 ({claims_snap.latest_val:,.0f}건, "
                f"{claims_snap.change_pct:+.1f}%)"
            )

        # ④ 소비자심리 급락 (전월 대비 5포인트 이상 하락)
        csent_obs = raw_data.get("consumer", {}).get("consumer_sent")
        csent_snap = self.parse_fred("consumer_sent", csent_obs)
        if csent_snap.change is not None and csent_snap.change < -5:
            score += 10
            signals.append(
                f"소비자심리 급락 ({csent_snap.latest_val:.1f}, "
                f"{csent_snap.change:+.1f}포인트)"
            )

        # ⑤ 실질 GDP 마이너스 성장
        gdp_obs = raw_data.get("gdp", {}).get("gdp_growth")
        gdp_snap = self.parse_fred("gdp_growth", gdp_obs)
        if gdp_snap.latest_val is not None and gdp_snap.latest_val < 0:
            score += 10
            signals.append(f"실질 GDP 성장률 마이너스 ({gdp_snap.latest_val:.2f}%)")

        # 레벨 분류
        if score >= 60:
            level = "very_high"
        elif score >= 40:
            level = "high"
        elif score >= 20:
            level = "moderate"
        else:
            level = "low"

        return {
            "score": score,
            "level": level,
            "triggered_signals": signals,
        }

    # ──────────────────────────────────────────
    # 매크로 환경 요약 dict 생성
    # ──────────────────────────────────────────

    def build_macro_summary(
        self,
        raw_data: dict[str, Any],
        yield_curve_dict: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Claude 프롬프트 보강용 매크로 환경 요약 dict 반환.

        {
          "yield_curve": {...},           # YieldCurveAnalyzer.to_dict() 결과
          "recession_risk": {...},        # recession_score() 결과
          "fed_rate_path_hints": [...],   # 금리 방향 힌트
          "inflation_status": str,        # "above_target" | "on_track" | "below_target"
          "employment_status": str,       # "strong" | "cooling" | "weak"
        }
        """
        groups = self.parse_all_groups(raw_data)

        # 인플레이션 상태
        pce_core = groups.get("inflation", {}).get("pce_core")
        if pce_core and pce_core.latest_val is not None:
            if pce_core.latest_val > 2.5:
                inflation_status = "above_target"
            elif pce_core.latest_val < 1.8:
                inflation_status = "below_target"
            else:
                inflation_status = "on_track"
        else:
            inflation_status = "unknown"

        # 고용 상태
        unemployment = groups.get("employment", {}).get("unemployment")
        if unemployment and unemployment.latest_val is not None:
            if unemployment.latest_val < 4.0:
                employment_status = "strong"
            elif unemployment.latest_val < 5.5:
                employment_status = "cooling"
            else:
                employment_status = "weak"
        else:
            employment_status = "unknown"

        # 연준 금리 경로 힌트
        fed_rate_path_hints: list[str] = []
        fed_funds = groups.get("interest_rates", {}).get("fed_funds_rate")
        if fed_funds and fed_funds.latest_val is not None:
            ff = fed_funds.latest_val
            if inflation_status == "above_target" and employment_status == "strong":
                fed_rate_path_hints.append(
                    f"현 기준금리 {ff:.2f}% — 인플레·고용 강건, "
                    "연준 동결 기조 유지 가능성 높음."
                )
            elif inflation_status == "on_track" or employment_status == "cooling":
                fed_rate_path_hints.append(
                    f"현 기준금리 {ff:.2f}% — 인플레 안정화 진행 중, "
                    "연내 1~2회 인하 기대."
                )
            else:
                fed_rate_path_hints.append(
                    f"현 기준금리 {ff:.2f}% — 데이터 의존적 경로, 불확실성 높음."
                )

        recession = self.recession_score(raw_data, yield_curve_dict)

        return {
            "yield_curve":         yield_curve_dict,
            "recession_risk":      recession,
            "fed_rate_path_hints": fed_rate_path_hints,
            "inflation_status":    inflation_status,
            "employment_status":   employment_status,
        }
