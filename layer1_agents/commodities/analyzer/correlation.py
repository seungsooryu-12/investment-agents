"""
원자재 간 / 매크로 상관관계 분석 모듈
DXY↔금, 유가↔인플레, 구리↔PMI 등 핵심 상관 쌍 분석
"""

import asyncio
import logging
from typing import Any, Optional

import numpy as np
import yfinance as yf

logger = logging.getLogger("agent.commodities.correlation")

# 상관관계 분석 대상 쌍
CORRELATION_PAIRS = {
    "dxy_gold": {
        "pair": ("DX-Y.NYB", "GC=F"),
        "description": "달러인덱스 ↔ 금 (역상관 정상)",
        "normal_range": (-0.7, -0.3),
    },
    "wti_inflation": {
        "pair": ("CL=F", "TIP"),    # TIP ETF as proxy for inflation expectations
        "description": "WTI ↔ 인플레 기대 (정상관)",
        "normal_range": (0.4, 0.7),
    },
    "copper_china": {
        "pair": ("HG=F", "FXI"),    # FXI ETF as proxy for China
        "description": "구리 ↔ 중국 경기 (정상관)",
        "normal_range": (0.3, 0.6),
    },
    "gold_real_rate": {
        "pair": ("GC=F", "TIP"),    # TIP의 가격 움직임 ≈ 실질금리 역방향
        "description": "금 ↔ 실질금리 (역상관 정상)",
        "normal_range": (-0.8, -0.5),
    },
    "wti_coal": {
        "pair": ("CL=F", "MTF=F"),
        "description": "WTI ↔ 석탄 (에너지 대체재 연동)",
        "normal_range": (0.2, 0.5),
    },
    "lithium_ev": {
        "pair": ("LIT", "DRIV"),    # DRIV = Global X Autonomous & EV ETF
        "description": "리튬 ETF ↔ EV 수요 (정상관)",
        "normal_range": (0.4, 0.7),
    },
}

DEFAULT_PERIOD = "6mo"


class CorrelationAnalyzer:
    """원자재 상관관계 분석기"""

    async def analyze_all(self, period: str = DEFAULT_PERIOD) -> dict[str, Any]:
        """전체 상관 쌍 분석"""

        logger.info(f"상관관계 분석 시작: {len(CORRELATION_PAIRS)}개 쌍, period={period}")

        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self._analyze_all_sync(period),
        )

        return result

    def _analyze_all_sync(self, period: str) -> dict[str, Any]:
        """상관 쌍 전체 분석 (sync)"""

        result = {}

        for pair_name, config in CORRELATION_PAIRS.items():
            try:
                ticker_a, ticker_b = config["pair"]
                corr_data = self._calc_correlation(ticker_a, ticker_b, period)

                if corr_data is not None:
                    normal_lo, normal_hi = config["normal_range"]
                    corr_val = corr_data["correlation"]

                    # 정상 범위 이탈 여부 판단
                    is_anomaly = (
                        corr_val is not None
                        and (corr_val < normal_lo or corr_val > normal_hi)
                    )

                    result[pair_name] = {
                        "description": config["description"],
                        "ticker_a": ticker_a,
                        "ticker_b": ticker_b,
                        "correlation": corr_val,
                        "normal_range": config["normal_range"],
                        "is_anomaly": is_anomaly,
                        "rolling_30d": corr_data.get("rolling_30d"),
                        "data_points": corr_data.get("data_points", 0),
                    }
                else:
                    result[pair_name] = {
                        "description": config["description"],
                        "correlation": None,
                        "error": "데이터 부족",
                    }

            except Exception as e:
                logger.warning(f"상관관계 분석 실패 ({pair_name}): {e}")
                result[pair_name] = {
                    "description": config.get("description", ""),
                    "correlation": None,
                    "error": str(e),
                }

        return result

    def _calc_correlation(
        self,
        ticker_a: str,
        ticker_b: str,
        period: str,
    ) -> Optional[dict[str, Any]]:
        """두 종목 간 상관계수 계산"""

        try:
            data_a = yf.download(ticker_a, period=period, interval="1d", progress=False)
            data_b = yf.download(ticker_b, period=period, interval="1d", progress=False)

            if data_a.empty or data_b.empty:
                return None

            # 날짜 기준으로 정렬, 교집합
            close_a = data_a["Close"].dropna()
            close_b = data_b["Close"].dropna()

            # 인덱스 교집합
            common_idx = close_a.index.intersection(close_b.index)
            if len(common_idx) < 30:
                logger.warning(f"{ticker_a}↔{ticker_b}: 공통 데이터 부족 ({len(common_idx)})")
                return None

            a = close_a.loc[common_idx].values.flatten().astype(float)
            b = close_b.loc[common_idx].values.flatten().astype(float)

            # 전체 기간 상관계수
            corr = float(np.corrcoef(a, b)[0, 1])

            # 최근 30일 롤링 상관
            rolling_30d = None
            if len(a) >= 30:
                rolling_30d = float(np.corrcoef(a[-30:], b[-30:])[0, 1])

            return {
                "correlation": round(corr, 4),
                "rolling_30d": round(rolling_30d, 4) if rolling_30d is not None else None,
                "data_points": len(common_idx),
            }

        except Exception as e:
            logger.error(f"상관계수 계산 오류 ({ticker_a}↔{ticker_b}): {e}")
            return None


def summarize_correlations(corr_data: dict[str, Any]) -> str:
    """상관관계 분석 결과를 텍스트로 요약 (Claude 프롬프트 삽입용)"""

    lines = []
    for pair_name, data in corr_data.items():
        if not isinstance(data, dict):
            continue

        desc = data.get("description", pair_name)
        corr = data.get("correlation")
        anomaly = data.get("is_anomaly", False)
        rolling = data.get("rolling_30d")

        if corr is None:
            lines.append(f"- {desc}: 데이터 부족")
            continue

        anomaly_flag = " ⚠️이상" if anomaly else ""
        rolling_str = f", 30일={rolling:.3f}" if rolling is not None else ""

        lines.append(f"- {desc}: {corr:.3f}{rolling_str}{anomaly_flag}")

    return "\n".join(lines) if lines else "상관관계 데이터 없음"
