"""
layer1_agents/us_market/collectors/fred_collector.py
FRED 기반 미국 주식시장 맥락 지표 수집기.

수집 항목:
    - HY/IG 크레딧 스프레드 (OAS)  → 신용 리스크 프록시
    - 연방기금금리 / 수익률 곡선 스프레드  → 금리 환경
    - 실질 10년 금리 (TIPS)         → 밸류에이션 할인율
    - M2 통화량                      → 유동성
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from typing import Any, Optional

from shared.data_fetcher import fetch_fred
from shared.utils import get_logger

from layer1_agents.us_market.config.us_market_config import (
    FRED_MARKET_SERIES,
    HY_SPREAD_CAUTION,
    HY_SPREAD_DANGER,
    YIELD_INVERSION_THRESHOLD,
)

logger = get_logger("us_market.collectors.fred")


class USMarketFredCollector:
    """FRED 기반 미국 주식시장 맥락 지표 수집기"""

    async def fetch_all(self, limit: int = 8) -> dict[str, Any]:
        """
        FRED_MARKET_SERIES 전체를 병렬 수집하고 파생 지표를 계산한다.

        Returns:
            {
              "raw":    {시리즈키: [{"date": ..., "value": ...}, ...]},
              "latest": {시리즈키: float},       # 최신값
              "signals": [str, ...],             # 감지된 경고 메시지
              "analysis_text": str,              # 프롬프트용 텍스트
            }
        """
        logger.info("FRED 미국시장 지표 수집 시작")
        raw = await self._fetch_all_series(limit=limit)
        latest = self._extract_latest(raw)
        signals = self._detect_signals(latest)
        analysis_text = self._to_analysis_text(latest, signals)

        ok_count = sum(1 for v in raw.values() if v)
        logger.info(f"FRED 수집 완료 — {ok_count}/{len(raw)}개 성공")
        return {
            "raw":           raw,
            "latest":        latest,
            "signals":       signals,
            "analysis_text": analysis_text,
        }

    # ── 내부 수집 ────────────────────────────────

    async def _fetch_all_series(self, limit: int) -> dict[str, Any]:
        async def _one(key: str, series_id: str) -> tuple[str, Any]:
            try:
                data = await fetch_fred(series_id, limit=limit)
                return key, data
            except Exception as exc:
                logger.warning(f"FRED [{key}={series_id}] 수집 실패: {exc}")
                return key, None

        pairs = await asyncio.gather(
            *[_one(k, v) for k, v in FRED_MARKET_SERIES.items()],
            return_exceptions=False,
        )
        return dict(pairs)

    # ── 최신값 추출 ──────────────────────────────

    @staticmethod
    def _extract_latest(raw: dict[str, Any]) -> dict[str, Optional[float]]:
        latest: dict[str, Optional[float]] = {}
        for key, observations in raw.items():
            if not observations:
                latest[key] = None
                continue
            # sort_order=desc 이므로 첫 번째가 최신
            for obs in observations:
                val = obs.get("value", ".")
                if val and val != ".":
                    try:
                        latest[key] = float(val)
                        break
                    except ValueError:
                        pass
            else:
                latest[key] = None
        return latest

    # ── 신호 감지 ────────────────────────────────

    @staticmethod
    def _detect_signals(latest: dict[str, Optional[float]]) -> list[str]:
        signals: list[str] = []

        # HY 크레딧 스프레드
        hy_oas = latest.get("hy_oas")
        if hy_oas is not None:
            if hy_oas >= HY_SPREAD_DANGER:
                signals.append(
                    f"🔴 HY 크레딧 스프레드 위험 수준: {hy_oas:.0f}bps (임계값 {HY_SPREAD_DANGER:.0f}bps)"
                )
            elif hy_oas >= HY_SPREAD_CAUTION:
                signals.append(
                    f"🟠 HY 크레딧 스프레드 주의 수준: {hy_oas:.0f}bps (임계값 {HY_SPREAD_CAUTION:.0f}bps)"
                )

        # 수익률 곡선 역전
        t10y2y = latest.get("t10y2y")
        if t10y2y is not None and t10y2y < YIELD_INVERSION_THRESHOLD:
            signals.append(
                f"⚠️ 10Y-2Y 수익률 곡선 역전: {t10y2y:+.2f}% → 경기침체 선행 지표"
            )

        t10y3m = latest.get("t10y3m")
        if t10y3m is not None and t10y3m < YIELD_INVERSION_THRESHOLD:
            signals.append(
                f"⚠️ 10Y-3M 수익률 곡선 역전: {t10y3m:+.2f}% → 경기침체 선행 지표"
            )

        # 실질 금리 급등 (주식 밸류에이션 압박)
        real10y = latest.get("real10y")
        if real10y is not None and real10y > 2.5:
            signals.append(
                f"🟡 실질 10년 금리 높음: {real10y:.2f}% → 주식 밸류에이션 압박"
            )

        return signals

    # ── 텍스트 생성 ──────────────────────────────

    @staticmethod
    def _to_analysis_text(
        latest: dict[str, Optional[float]],
        signals: list[str],
    ) -> str:
        def fmt(v: Optional[float], suffix: str = "") -> str:
            return f"{v:.2f}{suffix}" if v is not None else "N/A"

        lines = ["## FRED 주식시장 맥락 지표\n"]

        lines.append("### 크레딧 스프레드 (OAS, bps)")
        lines.append(f"- HY 스프레드:        {fmt(latest.get('hy_oas'))} bps")
        lines.append(f"- HY BB 스프레드:     {fmt(latest.get('hy_bb_oas'))} bps")
        lines.append(f"- IG 스프레드:        {fmt(latest.get('ig_oas'))} bps")

        lines.append("\n### 금리 환경")
        lines.append(f"- 연방기금금리:       {fmt(latest.get('fedfunds'), '%')}")
        lines.append(f"- 10Y-2Y 스프레드:    {fmt(latest.get('t10y2y'), '%')}")
        lines.append(f"- 10Y-3M 스프레드:    {fmt(latest.get('t10y3m'), '%')}")
        lines.append(f"- 실질 10년 금리:     {fmt(latest.get('real10y'), '%')}")

        lines.append("\n### 유동성")
        m2 = latest.get("m2")
        lines.append(f"- M2 통화량:          {fmt(m2)} Bn USD")

        if signals:
            lines.append("\n### 감지된 신호")
            for s in signals:
                lines.append(f"- {s}")

        return "\n".join(lines)
