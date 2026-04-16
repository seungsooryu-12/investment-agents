"""
layer1_agents/macro/collectors/fred_collector.py

FRED(Federal Reserve Economic Data) 전담 수집 모듈.

수집 그룹:
    1. 금리 / 중앙은행 정책 (FRED_INTEREST_RATES)
    2. 인플레이션 / PCE     (FRED_INFLATION)
    3. GDP / 생산           (FRED_GDP)
    4. 고용                 (FRED_EMPLOYMENT)
    5. 소비                 (FRED_CONSUMER)
    6. PMI / 무역           (FRED_PMI_TRADE)

모든 메서드는 async — asyncio.gather 로 병렬 수집한다.
"""

from __future__ import annotations

import asyncio
import traceback
from typing import Any

from shared.data_fetcher import fetch_fred
from shared.utils import get_logger

from layer1_agents.macro.config.macro_config import (
    FRED_CONSUMER,
    FRED_EMPLOYMENT,
    FRED_GDP,
    FRED_INFLATION,
    FRED_INTEREST_RATES,
    FRED_PMI_TRADE,
    WEEKLY_SERIES_KEYS,
    WEEKLY_SERIES_LIMIT,
)

logger = get_logger("macro.collectors.fred")


class FredCollector:
    """FRED 시리즈 그룹별 수집 클래스"""

    # ── 내부 유틸 ──────────────────────────────

    @staticmethod
    async def _fetch_group(
        series_dict: dict[str, str],
        limit: int = 6,
        weekly_limit: int | None = None,
    ) -> dict[str, Any]:
        """
        시리즈 dict 를 asyncio.gather 로 병렬 수집.

        Args:
            series_dict:  {로컬 키: FRED 시리즈 ID}
            limit:        기본 수집 개수
            weekly_limit: 주간 지표(WEEKLY_SERIES_KEYS)에 적용할 별도 limit
        """
        _weekly_limit = weekly_limit or limit

        async def _one(key: str, series_id: str) -> tuple[str, Any]:
            n = _weekly_limit if key in WEEKLY_SERIES_KEYS else limit
            try:
                data = await fetch_fred(series_id, limit=n)
                return key, data
            except Exception as exc:
                logger.warning(f"FRED [{key}={series_id}] 수집 실패: {exc}")
                return key, None

        pairs = await asyncio.gather(
            *[_one(k, v) for k, v in series_dict.items()],
            return_exceptions=False,
        )
        return dict(pairs)

    # ── 그룹별 수집 메서드 ──────────────────────

    async def fetch_interest_rates(self, limit: int = 10) -> dict[str, Any]:
        """금리 / 중앙은행 관련 지표 수집."""
        logger.info("금리 데이터 수집 시작")
        try:
            data = await self._fetch_group(FRED_INTEREST_RATES, limit=limit)
            ok = sum(1 for v in data.values() if v)
            logger.info(f"금리 데이터 수집 완료 — {ok}/{len(data)}개 성공")
            return data
        except Exception:
            logger.error(f"금리 데이터 수집 실패\n{traceback.format_exc()}")
            return {}

    async def fetch_inflation(self, limit: int = 6) -> dict[str, Any]:
        """인플레이션 / PCE 관련 지표 수집."""
        logger.info("인플레이션 데이터 수집 시작")
        try:
            data = await self._fetch_group(FRED_INFLATION, limit=limit)
            ok = sum(1 for v in data.values() if v)
            logger.info(f"인플레이션 데이터 수집 완료 — {ok}/{len(data)}개 성공")
            return data
        except Exception:
            logger.error(f"인플레이션 데이터 수집 실패\n{traceback.format_exc()}")
            return {}

    async def fetch_gdp(self, limit: int = 6) -> dict[str, Any]:
        """GDP / 생산 관련 지표 수집."""
        logger.info("GDP 데이터 수집 시작")
        try:
            data = await self._fetch_group(FRED_GDP, limit=limit)
            ok = sum(1 for v in data.values() if v)
            logger.info(f"GDP 데이터 수집 완료 — {ok}/{len(data)}개 성공")
            return data
        except Exception:
            logger.error(f"GDP 데이터 수집 실패\n{traceback.format_exc()}")
            return {}

    async def fetch_employment(self, limit: int = 6) -> dict[str, Any]:
        """고용 관련 지표 수집 (주간 지표는 WEEKLY_SERIES_LIMIT 적용)."""
        logger.info("고용 데이터 수집 시작")
        try:
            data = await self._fetch_group(
                FRED_EMPLOYMENT,
                limit=limit,
                weekly_limit=WEEKLY_SERIES_LIMIT,
            )
            ok = sum(1 for v in data.values() if v)
            logger.info(f"고용 데이터 수집 완료 — {ok}/{len(data)}개 성공")
            return data
        except Exception:
            logger.error(f"고용 데이터 수집 실패\n{traceback.format_exc()}")
            return {}

    async def fetch_consumer(self, limit: int = 6) -> dict[str, Any]:
        """소비 관련 지표 수집."""
        logger.info("소비 데이터 수집 시작")
        try:
            data = await self._fetch_group(FRED_CONSUMER, limit=limit)
            ok = sum(1 for v in data.values() if v)
            logger.info(f"소비 데이터 수집 완료 — {ok}/{len(data)}개 성공")
            return data
        except Exception:
            logger.error(f"소비 데이터 수집 실패\n{traceback.format_exc()}")
            return {}

    async def fetch_pmi_trade(self, limit: int = 6) -> dict[str, Any]:
        """PMI / 무역 관련 지표 수집."""
        logger.info("PMI/무역 데이터 수집 시작")
        try:
            data = await self._fetch_group(FRED_PMI_TRADE, limit=limit)
            ok = sum(1 for v in data.values() if v)
            logger.info(f"PMI/무역 데이터 수집 완료 — {ok}/{len(data)}개 성공")
            return data
        except Exception:
            logger.error(f"PMI/무역 데이터 수집 실패\n{traceback.format_exc()}")
            return {}

    async def fetch_all_groups(self, limit: int = 6) -> dict[str, dict[str, Any]]:
        """
        6개 그룹을 병렬로 수집하여 묶음 반환.

        Returns:
            {
              "interest_rates": {...},
              "inflation":      {...},
              "gdp":            {...},
              "employment":     {...},
              "consumer":       {...},
              "pmi_trade":      {...},
            }
        """
        results = await asyncio.gather(
            self.fetch_interest_rates(limit=max(limit, 10)),
            self.fetch_inflation(limit=limit),
            self.fetch_gdp(limit=limit),
            self.fetch_employment(limit=limit),
            self.fetch_consumer(limit=limit),
            self.fetch_pmi_trade(limit=limit),
            return_exceptions=True,
        )
        keys = ["interest_rates", "inflation", "gdp", "employment", "consumer", "pmi_trade"]
        output: dict[str, dict[str, Any]] = {}
        for key, val in zip(keys, results):
            if isinstance(val, Exception):
                logger.error(f"[macro.fred.{key}] 수집 실패: {val}")
                output[key] = {}
            else:
                output[key] = val
        return output
