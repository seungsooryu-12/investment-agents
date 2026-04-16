"""
layer1_agents/macro/analyzer/yield_curve.py

수익률 곡선 전문 분석 모듈.

계산 항목:
    - 미국 10Y-2Y 장단기 스프레드 (역전/정상화 판정)
    - 미국 10Y-3M 스프레드 (경기침체 선행 지표)
    - 한국 10Y-3Y 스프레드
    - 수익률 곡선 형태 분류: normal / flat / inverted / steepening / flattening
    - 역전 지속 기간 추적
    - 매크로 시사점 문장 생성 (Claude 프롬프트 보강용)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class CurveShape(str, Enum):
    NORMAL      = "normal"        # 정상 (장기 > 단기)
    FLAT        = "flat"          # 평탄
    INVERTED    = "inverted"      # 역전 (장기 < 단기) → 경기침체 신호
    STEEPENING  = "steepening"    # 가팔라지는 중 (스프레드 확대)
    FLATTENING  = "flattening"    # 평탄해지는 중 (스프레드 축소)


@dataclass
class YieldCurveSnapshot:
    """수익률 곡선 현재 상태 스냅샷"""
    # 미국 금리 (단위: %)
    us_2y:  Optional[float] = None
    us_10y: Optional[float] = None
    us_30y: Optional[float] = None

    # 스프레드 (단위: bp = basis point)
    spread_10y2y_bp: Optional[float] = None   # 10Y - 2Y
    spread_10y3m_bp: Optional[float] = None   # 10Y - 3M
    spread_30y10y_bp: Optional[float] = None  # 30Y - 10Y (장기 기울기)

    # 한국 국채
    kr_bond_3y:  Optional[float] = None
    kr_bond_10y: Optional[float] = None
    kr_spread_10y3y_bp: Optional[float] = None

    # 실질 금리
    real_rate_10y: Optional[float] = None

    # 기대 인플레이션 (BEI)
    breakeven_5y:  Optional[float] = None
    breakeven_10y: Optional[float] = None

    # 형태 분류
    us_curve_shape: CurveShape = CurveShape.NORMAL
    kr_curve_shape: CurveShape = CurveShape.NORMAL

    # 시사점 문장 (Claude 보강용)
    insights: list[str] = field(default_factory=list)


class YieldCurveAnalyzer:
    """수익률 곡선 분석 클래스"""

    # 역전/정상 판정 임계값 (bp)
    INVERSION_THRESHOLD_BP: float = -10.0   # -10bp 이하 → 역전
    FLAT_THRESHOLD_BP:      float =  20.0   # ±20bp 이내 → 평탄

    # ──────────────────────────────────────────
    # 메인 분석
    # ──────────────────────────────────────────

    def analyze(self, raw_data: dict[str, Any]) -> YieldCurveSnapshot:
        """
        raw_data 에서 수익률 곡선 관련 지표를 추출·분석.

        Args:
            raw_data: fetch_all() 결과물 (interest_rates, korea 키 포함)

        Returns:
            YieldCurveSnapshot 인스턴스
        """
        snap = YieldCurveSnapshot()

        # ── 미국 금리 추출 ────────────────────
        rates = raw_data.get("interest_rates", {})
        snap.us_2y  = self._latest_fred_value(rates.get("us_2y"))
        snap.us_10y = self._latest_fred_value(rates.get("us_10y"))
        snap.us_30y = self._latest_fred_value(rates.get("us_30y"))

        # FRED T10Y2Y 시리즈 (직접 제공하는 스프레드)
        fred_spread_10y2y = self._latest_fred_value(rates.get("yield_spread_10y2y"))
        fred_spread_10y3m = self._latest_fred_value(rates.get("yield_spread_10y3m"))

        # bp 변환 (FRED 값은 %, 1% = 100bp)
        if fred_spread_10y2y is not None:
            snap.spread_10y2y_bp = round(fred_spread_10y2y * 100, 1)
        elif snap.us_10y is not None and snap.us_2y is not None:
            snap.spread_10y2y_bp = round((snap.us_10y - snap.us_2y) * 100, 1)

        if fred_spread_10y3m is not None:
            snap.spread_10y3m_bp = round(fred_spread_10y3m * 100, 1)

        if snap.us_30y is not None and snap.us_10y is not None:
            snap.spread_30y10y_bp = round((snap.us_30y - snap.us_10y) * 100, 1)

        # ── 실질 금리 / BEI ───────────────────
        inflation = raw_data.get("inflation", {})
        snap.real_rate_10y = self._latest_fred_value(
            raw_data.get("interest_rates", {}).get("real_rate_10y")
        )
        snap.breakeven_5y  = self._latest_fred_value(inflation.get("breakeven_5y"))
        snap.breakeven_10y = self._latest_fred_value(inflation.get("breakeven_10y"))

        # ── 한국 국채 ─────────────────────────
        korea = raw_data.get("korea", {})
        snap.kr_bond_3y  = self._latest_ecos_value(korea.get("kr_bond_3y"))
        snap.kr_bond_10y = self._latest_ecos_value(korea.get("kr_bond_10y"))

        kr_spread = korea.get("kr_spread_10y3y")
        if kr_spread is not None:
            snap.kr_spread_10y3y_bp = kr_spread   # BokEcosCollector 가 이미 bp 로 반환
        elif snap.kr_bond_10y and snap.kr_bond_3y:
            snap.kr_spread_10y3y_bp = round((snap.kr_bond_10y - snap.kr_bond_3y) * 100, 1)

        # ── 곡선 형태 분류 ────────────────────
        snap.us_curve_shape = self._classify_shape(snap.spread_10y2y_bp)
        snap.kr_curve_shape = self._classify_shape(snap.kr_spread_10y3y_bp)

        # ── 시사점 생성 ───────────────────────
        snap.insights = self._generate_insights(snap)

        return snap

    def to_dict(self, snap: YieldCurveSnapshot) -> dict[str, Any]:
        """YieldCurveSnapshot → dict (Claude 프롬프트 주입용)"""
        return {
            "us_rates": {
                "2y":  snap.us_2y,
                "10y": snap.us_10y,
                "30y": snap.us_30y,
            },
            "us_spreads_bp": {
                "10y_2y":  snap.spread_10y2y_bp,
                "10y_3m":  snap.spread_10y3m_bp,
                "30y_10y": snap.spread_30y10y_bp,
            },
            "real_rates": {
                "real_10y":     snap.real_rate_10y,
                "breakeven_5y": snap.breakeven_5y,
                "breakeven_10y":snap.breakeven_10y,
            },
            "korea": {
                "bond_3y":          snap.kr_bond_3y,
                "bond_10y":         snap.kr_bond_10y,
                "spread_10y3y_bp":  snap.kr_spread_10y3y_bp,
                "curve_shape":      snap.kr_curve_shape.value,
            },
            "us_curve_shape": snap.us_curve_shape.value,
            "insights":       snap.insights,
        }

    # ──────────────────────────────────────────
    # 형태 분류
    # ──────────────────────────────────────────

    def _classify_shape(self, spread_bp: Optional[float]) -> CurveShape:
        """
        스프레드 bp 값으로 곡선 형태 분류.
        """
        if spread_bp is None:
            return CurveShape.NORMAL
        if spread_bp <= self.INVERSION_THRESHOLD_BP:
            return CurveShape.INVERTED
        if abs(spread_bp) <= self.FLAT_THRESHOLD_BP:
            return CurveShape.FLAT
        return CurveShape.NORMAL

    # ──────────────────────────────────────────
    # 시사점 문장 생성
    # ──────────────────────────────────────────

    def _generate_insights(self, snap: YieldCurveSnapshot) -> list[str]:
        """투자 시사점 문장 리스트 생성 (Claude 보강용)."""
        insights: list[str] = []

        # 미국 10Y-2Y 스프레드
        if snap.spread_10y2y_bp is not None:
            sp = snap.spread_10y2y_bp
            if snap.us_curve_shape == CurveShape.INVERTED:
                insights.append(
                    f"미국 10Y-2Y 수익률 곡선 역전 지속 ({sp:+.0f}bp) — "
                    "역사적으로 향후 12~18개월 내 경기침체 신호."
                )
            elif snap.us_curve_shape == CurveShape.FLAT:
                insights.append(
                    f"미국 10Y-2Y 스프레드 평탄화 ({sp:+.0f}bp) — "
                    "경제 불확실성 확대, 연준 정책 경로 혼조."
                )
            else:
                insights.append(
                    f"미국 10Y-2Y 스프레드 정상화 ({sp:+.0f}bp) — "
                    "경기침체 우려 완화, 중장기 성장 기대 회복."
                )

        # 10Y-3M 스프레드 (더 강력한 경기침체 예측력)
        if snap.spread_10y3m_bp is not None:
            sp = snap.spread_10y3m_bp
            if sp < 0:
                insights.append(
                    f"10Y-3M 스프레드 역전 ({sp:+.0f}bp) — "
                    "뉴욕연준 경기침체 확률 모형의 핵심 입력값, "
                    "경기침체 신호 강도 높음."
                )

        # 실질 금리
        if snap.real_rate_10y is not None:
            rr = snap.real_rate_10y
            if rr > 2.0:
                insights.append(
                    f"실질 10년 금리 {rr:.2f}% — 긴축적 금융 여건 유지, "
                    "성장주·부동산 밸류에이션 압박."
                )
            elif rr < 0:
                insights.append(
                    f"실질 10년 금리 {rr:.2f}% (음수) — "
                    "완화적 여건, 위험 자산·금 선호 환경."
                )

        # 기대 인플레이션
        if snap.breakeven_10y is not None:
            bei = snap.breakeven_10y
            if bei > 2.5:
                insights.append(
                    f"10년 기대인플레이션(BEI) {bei:.2f}% — "
                    "연준 목표(2%) 상회, 추가 긴축 압력 잔존."
                )
            elif bei < 1.8:
                insights.append(
                    f"10년 기대인플레이션(BEI) {bei:.2f}% — "
                    "디플레이션 우려, 조기 금리 인하 기대 부각."
                )

        # 한국 스프레드
        if snap.kr_spread_10y3y_bp is not None:
            ksp = snap.kr_spread_10y3y_bp
            if snap.kr_curve_shape == CurveShape.INVERTED:
                insights.append(
                    f"한국 10Y-3Y 스프레드 역전 ({ksp:+.0f}bp) — "
                    "한국은행 추가 인상 부담 or 경기 둔화 우려."
                )
            else:
                insights.append(
                    f"한국 10Y-3Y 스프레드 {ksp:+.0f}bp — "
                    "정상 기울기 유지, 외국인 채권 매수 유입 환경."
                )

        return insights

    # ──────────────────────────────────────────
    # 데이터 추출 유틸
    # ──────────────────────────────────────────

    @staticmethod
    def _latest_fred_value(obs_list: Any) -> Optional[float]:
        """FRED obs_list(desc 정렬) 에서 최신 float 값 추출."""
        try:
            if not obs_list or not isinstance(obs_list, list):
                return None
            val = obs_list[0].get("value")
            return float(val) if val not in (None, ".", "") else None
        except Exception:
            return None

    @staticmethod
    def _latest_ecos_value(rows: Any) -> Optional[float]:
        """ECOS rows(asc 정렬) 에서 최신 float 값 추출."""
        try:
            if not rows or not isinstance(rows, list):
                return None
            val = rows[-1].get("DATA_VALUE")
            return float(val) if val not in (None, "", ".") else None
        except Exception:
            return None
