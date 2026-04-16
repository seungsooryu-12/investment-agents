"""
layer1_agents/macro/reporter/daily_report.py

일간 거시경제 리포트 조립기.

역할:
    - AgentReport + YieldCurveSnapshot + 경기침체 리스크 스코어를
      통합하여 최종 일간 리포트 dict 생성
    - 수익률 곡선 시사점을 AgentReport.key_signals 에 자동 주입
    - 경기침체 스코어가 높을 때 risks 리스트에 경고 추가
"""

from __future__ import annotations

from typing import Any

from shared.schema import AgentReport, KeySignal, Sentiment
from shared.utils import get_logger, today_str

from layer1_agents.macro.analyzer.yield_curve import YieldCurveSnapshot, CurveShape

logger = get_logger("macro.reporter.daily")


class MacroDailyReporter:
    """일간 매크로 리포트 조립 클래스"""

    # 경기침체 스코어 임계값
    RECESSION_WARN_THRESHOLD = 40   # 이상이면 risks 에 경고 추가

    def build(
        self,
        report: AgentReport,
        yield_snap: YieldCurveSnapshot,
        recession_risk: dict[str, Any],
        raw_data: dict[str, Any],
    ) -> AgentReport:
        """
        Claude 분석 결과(report)에 수익률 곡선·경기침체 신호를 보강.

        Args:
            report:         MacroClaudeEngine.analyze() 결과
            yield_snap:     YieldCurveAnalyzer.analyze() 결과
            recession_risk: IndicatorParser.recession_score() 결과
            raw_data:       fetch_all() 원시 데이터

        Returns:
            보강된 AgentReport
        """
        # ── 1. 수익률 곡선 시사점 → key_signals 앞에 주입 ─────
        yc_signals = self._yield_curve_signals(yield_snap)
        report.key_signals = yc_signals + list(report.key_signals)

        # ── 2. 경기침체 스코어 → risks 맨 앞에 주입 ──────────
        recession_signals = self._recession_risk_signals(recession_risk)
        if recession_signals:
            report.risks = recession_signals + list(report.risks)

        # ── 3. sentiment 보정 (경기침체 스코어 very_high 시 강제 bearish) ──
        if recession_risk.get("level") == "very_high":
            if report.sentiment not in (Sentiment.BEARISH,):
                logger.info(
                    "경기침체 스코어 very_high → sentiment 강제 bearish 보정"
                )
                report.sentiment = Sentiment.BEARISH
                report.confidence = min(report.confidence, 0.7)

        # ── 4. summary 첫 줄에 날짜 태그 추가 ────────────────
        date_tag = f"[{today_str()}]"
        if report.summary and not report.summary[0].startswith("["):
            report.summary[0] = f"{date_tag} {report.summary[0]}"

        logger.info(
            f"일간 리포트 조립 완료 — "
            f"signals={len(report.key_signals)}, "
            f"recession_level={recession_risk.get('level', 'N/A')}"
        )
        return report

    # ──────────────────────────────────────────
    # 수익률 곡선 시그널 생성
    # ──────────────────────────────────────────

    def _yield_curve_signals(
        self,
        snap: YieldCurveSnapshot,
    ) -> list[KeySignal]:
        """YieldCurveSnapshot → KeySignal 리스트 변환."""
        signals: list[KeySignal] = []

        # 10Y-2Y 스프레드
        if snap.spread_10y2y_bp is not None:
            significance = (
                "high" if snap.us_curve_shape == CurveShape.INVERTED
                else "medium"
            )
            signals.append(KeySignal(
                name="미국 10Y-2Y 스프레드",
                value=f"{snap.spread_10y2y_bp:+.0f}",
                unit="bp",
                change="",
                significance=significance,
                description=self._shape_desc(snap.us_curve_shape, snap.spread_10y2y_bp),
            ))

        # 실질 10년 금리
        if snap.real_rate_10y is not None:
            sig = "high" if snap.real_rate_10y > 2.0 else "medium"
            signals.append(KeySignal(
                name="미국 실질 10년 금리",
                value=f"{snap.real_rate_10y:.2f}",
                unit="%",
                change="",
                significance=sig,
                description=(
                    "긴축적 실질금리 — 성장주·부동산 밸류에이션 압박"
                    if snap.real_rate_10y > 2.0
                    else "완화적 실질금리 — 위험자산·금 선호 환경"
                    if snap.real_rate_10y < 0
                    else "중립적 실질금리 수준"
                ),
            ))

        # 10년 기대인플레이션
        if snap.breakeven_10y is not None:
            signals.append(KeySignal(
                name="10년 기대인플레이션(BEI)",
                value=f"{snap.breakeven_10y:.2f}",
                unit="%",
                change="",
                significance="high" if snap.breakeven_10y > 2.5 else "medium",
                description=(
                    f"연준 목표 2% {'상회' if snap.breakeven_10y > 2.0 else '하회'} — "
                    f"{'추가 긴축 압력' if snap.breakeven_10y > 2.5 else '인하 기대 부각' if snap.breakeven_10y < 1.8 else '안정적'}"
                ),
            ))

        # 한국 장단기 스프레드
        if snap.kr_spread_10y3y_bp is not None:
            signals.append(KeySignal(
                name="한국 10Y-3Y 스프레드",
                value=f"{snap.kr_spread_10y3y_bp:+.0f}",
                unit="bp",
                change="",
                significance=(
                    "high" if snap.kr_curve_shape == CurveShape.INVERTED
                    else "low"
                ),
                description=self._shape_desc(
                    snap.kr_curve_shape, snap.kr_spread_10y3y_bp, country="KR"
                ),
            ))

        return signals

    # ──────────────────────────────────────────
    # 경기침체 리스크 시그널
    # ──────────────────────────────────────────

    def _recession_risk_signals(
        self,
        recession_risk: dict[str, Any],
    ) -> list[str]:
        """경기침체 스코어가 임계값 이상이면 risks 경고 문자열 생성."""
        score = recession_risk.get("score", 0)
        level = recession_risk.get("level", "low")
        triggered = recession_risk.get("triggered_signals", [])

        if score < self.RECESSION_WARN_THRESHOLD:
            return []

        level_labels = {
            "high":      "⚠️ 경기침체 위험 높음",
            "very_high": "🚨 경기침체 위험 매우 높음",
        }
        label = level_labels.get(level, "")
        if not label:
            return []

        risks = [
            f"{label} (복합 스코어 {score}/100): "
            + ", ".join(triggered[:3])
        ]
        return risks

    @staticmethod
    def _shape_desc(
        shape: CurveShape,
        spread_bp: float,
        country: str = "US",
    ) -> str:
        """수익률 곡선 형태 → 한 줄 설명 문자열."""
        prefix = "한국" if country == "KR" else "미국"
        if shape == CurveShape.INVERTED:
            return f"{prefix} 수익률 곡선 역전 — 경기침체 선행 신호"
        if shape == CurveShape.FLAT:
            return f"{prefix} 수익률 곡선 평탄화 — 정책 불확실성 구간"
        return f"{prefix} 수익률 곡선 정상 ({spread_bp:+.0f}bp) — 경기 확장 환경"
