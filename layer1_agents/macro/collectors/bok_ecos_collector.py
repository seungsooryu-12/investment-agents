"""
layer1_agents/macro/collectors/bok_ecos_collector.py

한국은행 ECOS(경제통계시스템) 전담 수집 모듈.

수집 지표:
    - 기준금리 (월간)
    - 소비자물가지수 CPI (월간)
    - 국고채 3년 유통수익률 (일간)
    - 국고채 10년 유통수익률 (일간)
    - 광의통화 M2 (월간)

파생 계산:
    - 한국 장단기 스프레드 (10년 - 3년)
    - CPI 전월 대비 변화율
"""

from __future__ import annotations

import asyncio
import traceback
from datetime import datetime, timedelta
from typing import Any

from shared.data_fetcher import fetch_bok_ecos
from shared.utils import get_logger

from layer1_agents.macro.config.macro_config import BOK_SERIES

logger = get_logger("macro.collectors.bok_ecos")


class BokEcosCollector:
    """한국은행 ECOS 데이터 수집 클래스"""

    # ECOS 조회 기간 (일)
    LOOKBACK_DAYS: int = 180

    # ──────────────────────────────────────────
    # 날짜 범위 계산
    # ──────────────────────────────────────────

    def _date_range(self, period_type: str) -> tuple[str, str]:
        """
        period_type 에 따라 (start, end) 문자열 반환.

        - 'M' (월간): YYYYMM 형식
        - 'D' (일간): YYYYMMDD 형식
        """
        today = datetime.today()
        start = today - timedelta(days=self.LOOKBACK_DAYS)
        if period_type == "M":
            return start.strftime("%Y%m"), today.strftime("%Y%m")
        else:
            return start.strftime("%Y%m%d"), today.strftime("%Y%m%d")

    # ──────────────────────────────────────────
    # 단일 시리즈 수집
    # ──────────────────────────────────────────

    async def _fetch_one(self, series: dict[str, str]) -> tuple[str, Any]:
        """단일 BOK 시리즈를 수집하여 (name, data) 반환."""
        name = series["name"]
        start, end = self._date_range(series["period_type"])
        try:
            data = await fetch_bok_ecos(
                stat_code=series["stat_code"],
                item_code=series["item_code"],
                start_date=start,
                end_date=end,
                period_type=series["period_type"],
            )
            logger.debug(f"ECOS [{name}] 수집 성공 — {len(data) if data else 0}건")
            return name, data
        except Exception as exc:
            logger.warning(f"ECOS [{name}] 수집 실패: {exc}")
            return name, None

    # ──────────────────────────────────────────
    # 전체 수집 (병렬)
    # ──────────────────────────────────────────

    async def fetch_all(self) -> dict[str, Any]:
        """
        BOK_SERIES 전체를 병렬 수집.

        Returns:
            {
              "bok_base_rate": [...],
              "bok_cpi":       [...],
              "kr_bond_3y":    [...],
              "kr_bond_10y":   [...],
              "kr_m2":         [...],
              "kr_spread_10y3y": float | None,   # 파생: 장단기 스프레드
              "bok_cpi_mom":     float | None,   # 파생: CPI 전월 대비
            }
        """
        logger.info("한국은행 ECOS 데이터 수집 시작")

        pairs = await asyncio.gather(
            *[self._fetch_one(s) for s in BOK_SERIES],
            return_exceptions=False,
        )
        result: dict[str, Any] = dict(pairs)

        # ── 파생 지표 계산 ────────────────────
        result["kr_spread_10y3y"] = self._calc_bond_spread(
            result.get("kr_bond_10y"),
            result.get("kr_bond_3y"),
        )
        result["bok_cpi_mom"] = self._calc_cpi_mom(result.get("bok_cpi"))

        ok = sum(1 for k, v in result.items() if v is not None and not k.startswith("kr_spread") and not k.endswith("_mom"))
        logger.info(f"ECOS 수집 완료 — {ok}/{len(BOK_SERIES)}개 성공")
        return result

    # ──────────────────────────────────────────
    # 파생 지표 계산
    # ──────────────────────────────────────────

    @staticmethod
    def _calc_bond_spread(
        bond_10y: list[dict] | None,
        bond_3y:  list[dict] | None,
    ) -> float | None:
        """
        한국 10년 - 3년 국고채 스프레드 계산 (단위: bp).

        ECOS 일간 데이터는 오름차순 정렬 → 마지막 값이 최신.
        """
        try:
            v10 = float(bond_10y[-1]["DATA_VALUE"])
            v3  = float(bond_3y[-1]["DATA_VALUE"])
            spread_bp = round((v10 - v3) * 100, 1)
            return spread_bp
        except Exception:
            return None

    @staticmethod
    def _calc_cpi_mom(cpi_data: list[dict] | None) -> float | None:
        """CPI 전월 대비 변화율 계산 (%)."""
        try:
            if not cpi_data or len(cpi_data) < 2:
                return None
            # ECOS 월간 데이터는 오름차순
            latest   = float(cpi_data[-1]["DATA_VALUE"])
            previous = float(cpi_data[-2]["DATA_VALUE"])
            if previous == 0:
                return None
            return round((latest - previous) / previous * 100, 3)
        except Exception:
            return None
