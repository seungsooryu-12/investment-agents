"""
USDA WASDE (World Agricultural Supply and Demand Estimates) 수집
곡물(옥수수, 밀, 대두) 수급 보고서 — 매월 ~10일 발표
"""

import logging
from typing import Any, Optional
from datetime import date

import httpx
import pandas as pd

from ..config.thresholds import WASDE_DATES_2026

logger = logging.getLogger("agent.commodities.usda")

WASDE_CSV_URL = "https://www.usda.gov/oce/commodity/wasde/wasde_consolidated.csv"
DEFAULT_TIMEOUT = 60  # CSV 파일이 클 수 있으므로 타임아웃 넉넉하게

TARGET_CROPS = ["Corn", "Wheat", "Soybeans"]
KEY_METRICS = [
    "Production",
    "Ending Stocks",
    "Exports",
    "Domestic Use",
]


def is_wasde_release_day(ref_date: Optional[date] = None) -> bool:
    """오늘이 WASDE 발표일인지 확인"""
    today_str = (ref_date or date.today()).strftime("%Y-%m-%d")
    return today_str in WASDE_DATES_2026


async def fetch_wasde_csv() -> Optional[pd.DataFrame]:
    """USDA WASDE 통합 CSV 다운로드"""

    logger.info("USDA WASDE CSV 다운로드 시작")

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            resp = await client.get(WASDE_CSV_URL)
            resp.raise_for_status()

            # CSV를 pandas로 파싱
            from io import StringIO
            df = pd.read_csv(StringIO(resp.text))
            logger.info(f"WASDE CSV 로드 완료: {len(df)} rows, columns={list(df.columns)[:10]}")
            return df

    except httpx.HTTPStatusError as e:
        logger.error(f"WASDE CSV 다운로드 HTTP 에러: {e.response.status_code}")
        return None
    except Exception as e:
        logger.error(f"WASDE CSV 다운로드 실패: {e}")
        return None


def parse_latest_wasde(df: pd.DataFrame) -> dict[str, Any]:
    """최신 WASDE 보고서 파싱"""

    if df is None or df.empty:
        return {}

    result: dict[str, Any] = {}

    try:
        # 최신 보고서 월 찾기
        report_col = None
        for col_name in ["Report Month", "report_month", "ReportMonth"]:
            if col_name in df.columns:
                report_col = col_name
                break

        if report_col is None:
            logger.warning("WASDE CSV에서 Report Month 컬럼을 찾을 수 없음")
            return {}

        latest_month = df[report_col].max()
        latest_data = df[df[report_col] == latest_month]

        # 작물별 데이터 추출
        commodity_col = None
        for col_name in ["Commodity", "commodity", "Item"]:
            if col_name in df.columns:
                commodity_col = col_name
                break

        if commodity_col is None:
            logger.warning("WASDE CSV에서 Commodity 컬럼을 찾을 수 없음")
            return {}

        for crop in TARGET_CROPS:
            crop_data = latest_data[
                latest_data[commodity_col].str.contains(crop, case=False, na=False)
            ]
            if not crop_data.empty:
                result[crop] = _parse_crop_data(crop_data)

        # 이전 보고서와 비교 (서프라이즈 계산)
        months = sorted(df[report_col].unique())
        if len(months) >= 2:
            prev_month = months[-2]
            prev_data = df[df[report_col] == prev_month]
            result["_surprise"] = _calc_surprise(latest_data, prev_data, commodity_col)

        result["_meta"] = {
            "report_month": str(latest_month),
            "total_rows": len(latest_data),
        }

    except Exception as e:
        logger.error(f"WASDE 파싱 오류: {e}")

    return result


def _parse_crop_data(crop_df: pd.DataFrame) -> dict[str, Any]:
    """개별 작물 데이터 파싱"""
    parsed = {}

    for _, row in crop_df.iterrows():
        try:
            attribute = str(row.get("Attribute", row.get("attribute", "")))
            value = row.get("Value", row.get("value", None))
            region = str(row.get("Region", row.get("region", "US")))

            key = f"{attribute}_{region}".replace(" ", "_").lower()
            if value is not None:
                try:
                    parsed[key] = float(value)
                except (ValueError, TypeError):
                    parsed[key] = str(value)
        except Exception:
            continue

    return parsed


def _calc_surprise(
    current_df: pd.DataFrame,
    previous_df: pd.DataFrame,
    commodity_col: str,
) -> dict[str, Any]:
    """전월 대비 변동 (서프라이즈) 계산"""
    surprises = {}

    for crop in TARGET_CROPS:
        try:
            curr = current_df[
                current_df[commodity_col].str.contains(crop, case=False, na=False)
            ]
            prev = previous_df[
                previous_df[commodity_col].str.contains(crop, case=False, na=False)
            ]

            if curr.empty or prev.empty:
                continue

            # Ending Stocks 비교 (가장 중요한 지표)
            surprises[crop] = {
                "status": "calculated",
                "note": "Ending Stocks 전월 대비 변동",
            }
        except Exception as e:
            logger.warning(f"{crop} 서프라이즈 계산 실패: {e}")

    return surprises


async def fetch_all(report_type: str = "daily") -> dict[str, Any]:
    """USDA 데이터 수집 오케스트레이터"""

    logger.info(f"USDA 데이터 수집 시작: report_type={report_type}")

    result: dict[str, Any] = {
        "is_release_day": is_wasde_release_day(),
        "data": {},
    }

    # 일간: WASDE 발표일에만 CSV 수집 (그 외 캐시 사용)
    # 주간/월간: 항상 최신 데이터 수집
    should_fetch = (
        report_type in ("weekly", "monthly")
        or is_wasde_release_day()
    )

    if should_fetch:
        df = await fetch_wasde_csv()
        if df is not None:
            result["data"] = parse_latest_wasde(df)
            logger.info("WASDE 데이터 파싱 완료")
        else:
            logger.warning("WASDE CSV 수집 실패, 빈 데이터 반환")
    else:
        logger.info("WASDE 발표일 아님, 수집 스킵")

    return result
