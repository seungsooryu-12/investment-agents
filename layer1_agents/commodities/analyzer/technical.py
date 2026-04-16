"""
원자재 기술적 분석 모듈
주요 4종(WTI, 금, 구리, 옥수수)의 MA, RSI, MACD, 볼린저밴드 산출

TA-Lib 설치 불가 환경에서는 numpy 기반 fallback 사용
"""

import asyncio
import logging
from typing import Any, Optional

import numpy as np
import yfinance as yf

from ..config.commodity_master import TECHNICAL_TARGETS

logger = logging.getLogger("agent.commodities.technical")

# TA-Lib 사용 가능 여부 확인
try:
    import talib
    HAS_TALIB = True
    logger.info("TA-Lib 사용 가능")
except ImportError:
    HAS_TALIB = False
    logger.info("TA-Lib 미설치, numpy fallback 사용")


class TechnicalAnalyzer:
    """원자재 기술적 지표 분석기"""

    TARGETS = TECHNICAL_TARGETS

    async def analyze_all(self, period: str = "6mo") -> dict[str, Any]:
        """전체 대상 기술적 분석 (async)"""

        logger.info(f"기술적 분석 시작: {list(self.TARGETS.keys())}, period={period}")

        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: self._analyze_all_sync(period),
        )
        return result

    def _analyze_all_sync(self, period: str) -> dict[str, Any]:
        """전체 대상 기술적 분석 (sync)"""
        result = {}

        for name, ticker in self.TARGETS.items():
            try:
                analysis = self._analyze_single(ticker, period)
                if analysis:
                    analysis["name"] = name
                    result[name] = analysis
            except Exception as e:
                logger.error(f"기술적 분석 실패 ({name}): {e}")

        return result

    def _analyze_single(self, ticker: str, period: str = "6mo") -> Optional[dict[str, Any]]:
        """개별 종목 기술적 분석"""

        df = yf.download(ticker, period=period, interval="1d", progress=False)
        if df.empty or len(df) < 30:
            logger.warning(f"{ticker}: 데이터 부족 (len={len(df)})")
            return None

        close = df["Close"].values.flatten().astype(float)
        high = df["High"].values.flatten().astype(float)
        low = df["Low"].values.flatten().astype(float)

        result = {
            "ticker": ticker,
            "last_close": float(close[-1]),
            "prev_close": float(close[-2]) if len(close) >= 2 else None,
            "data_points": len(close),
        }

        # 이동평균
        result["ma_20"] = self._sma(close, 20)
        result["ma_60"] = self._sma(close, 60)
        result["ma_120"] = self._sma(close, 120)

        # RSI
        result["rsi_14"] = self._rsi(close, 14)

        # MACD
        result["macd"] = self._macd(close)

        # 볼린저밴드
        result["bollinger"] = self._bollinger(close, 20, 2)

        # 추세 판단
        result["trend"] = self._determine_trend(close, result)

        # 지지/저항 레벨
        result["support_resistance"] = self._support_resistance(close, high, low)

        return result

    # ──────────────────────────────────────────
    # 기술적 지표 계산 (TA-Lib 또는 numpy fallback)
    # ──────────────────────────────────────────

    def _sma(self, close: np.ndarray, period: int) -> Optional[float]:
        """단순이동평균"""
        if len(close) < period:
            return None

        if HAS_TALIB:
            sma = talib.SMA(close, timeperiod=period)
            return float(sma[-1]) if not np.isnan(sma[-1]) else None
        else:
            return float(np.mean(close[-period:]))

    def _rsi(self, close: np.ndarray, period: int = 14) -> Optional[float]:
        """RSI (Relative Strength Index)"""
        if len(close) < period + 1:
            return None

        if HAS_TALIB:
            rsi = talib.RSI(close, timeperiod=period)
            return float(rsi[-1]) if not np.isnan(rsi[-1]) else None
        else:
            return self._rsi_numpy(close, period)

    def _rsi_numpy(self, close: np.ndarray, period: int) -> Optional[float]:
        """RSI numpy 구현"""
        deltas = np.diff(close)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)

        avg_gain = np.mean(gains[-period:])
        avg_loss = np.mean(losses[-period:])

        if avg_loss == 0:
            return 100.0

        rs = avg_gain / avg_loss
        return float(round(100 - (100 / (1 + rs)), 2))

    def _macd(self, close: np.ndarray) -> dict[str, Optional[float]]:
        """MACD (12, 26, 9)"""
        result = {"macd_line": None, "signal_line": None, "histogram": None}

        if len(close) < 35:
            return result

        if HAS_TALIB:
            macd, signal, hist = talib.MACD(close, 12, 26, 9)
            result["macd_line"] = float(macd[-1]) if not np.isnan(macd[-1]) else None
            result["signal_line"] = float(signal[-1]) if not np.isnan(signal[-1]) else None
            result["histogram"] = float(hist[-1]) if not np.isnan(hist[-1]) else None
        else:
            ema12 = self._ema(close, 12)
            ema26 = self._ema(close, 26)
            if ema12 is not None and ema26 is not None:
                macd_line = ema12 - ema26
                result["macd_line"] = float(round(macd_line, 4))
                # signal, histogram은 단순 근사
                result["signal_line"] = None
                result["histogram"] = None

        return result

    def _bollinger(self, close: np.ndarray, period: int = 20, std_dev: float = 2.0) -> dict[str, Optional[float]]:
        """볼린저밴드"""
        result = {"upper": None, "middle": None, "lower": None, "width": None}

        if len(close) < period:
            return result

        if HAS_TALIB:
            upper, middle, lower = talib.BBANDS(close, timeperiod=period, nbdevup=std_dev, nbdevdn=std_dev)
            result["upper"] = float(upper[-1]) if not np.isnan(upper[-1]) else None
            result["middle"] = float(middle[-1]) if not np.isnan(middle[-1]) else None
            result["lower"] = float(lower[-1]) if not np.isnan(lower[-1]) else None
        else:
            sma = np.mean(close[-period:])
            std = np.std(close[-period:])
            result["upper"] = float(round(sma + std_dev * std, 4))
            result["middle"] = float(round(sma, 4))
            result["lower"] = float(round(sma - std_dev * std, 4))

        if result["upper"] and result["lower"]:
            result["width"] = float(round(result["upper"] - result["lower"], 4))

        return result

    def _ema(self, close: np.ndarray, period: int) -> Optional[float]:
        """지수이동평균 (numpy)"""
        if len(close) < period:
            return None
        multiplier = 2.0 / (period + 1)
        ema = close[-period]
        for price in close[-period + 1:]:
            ema = (price - ema) * multiplier + ema
        return float(ema)

    def _determine_trend(self, close: np.ndarray, indicators: dict) -> str:
        """추세 판단 (상승/하락/횡보)"""
        ma20 = indicators.get("ma_20")
        ma60 = indicators.get("ma_60")
        last = float(close[-1])

        if ma20 is None or ma60 is None:
            return "unknown"

        # 정배열: 가격 > MA20 > MA60 → 상승
        if last > ma20 > ma60:
            return "uptrend"
        # 역배열: 가격 < MA20 < MA60 → 하락
        elif last < ma20 < ma60:
            return "downtrend"
        else:
            return "sideways"

    def _support_resistance(
        self, close: np.ndarray, high: np.ndarray, low: np.ndarray,
    ) -> dict[str, Optional[float]]:
        """간단한 지지/저항 레벨 산출"""
        if len(close) < 20:
            return {"support": None, "resistance": None}

        # 최근 20일 기준
        recent_low = float(np.min(low[-20:]))
        recent_high = float(np.max(high[-20:]))

        return {
            "support": round(recent_low, 4),
            "resistance": round(recent_high, 4),
        }


def summarize_technical(tech_data: dict[str, Any]) -> str:
    """기술적 분석 결과를 텍스트로 요약 (Claude 프롬프트 삽입용)"""

    lines = []
    for name, data in tech_data.items():
        if not isinstance(data, dict):
            continue

        last = data.get("last_close", "N/A")
        trend = data.get("trend", "N/A")
        rsi = data.get("rsi_14")
        ma20 = data.get("ma_20")
        bb = data.get("bollinger", {})

        rsi_str = f"RSI={rsi:.1f}" if rsi is not None else "RSI=N/A"
        ma20_str = f"MA20={ma20:.2f}" if ma20 is not None else "MA20=N/A"
        bb_upper = bb.get("upper", "N/A")
        bb_lower = bb.get("lower", "N/A")

        macd_data = data.get("macd", {})
        macd_line = macd_data.get("macd_line")
        macd_str = f"MACD={macd_line:.4f}" if macd_line is not None else "MACD=N/A"

        sr = data.get("support_resistance", {})
        support = sr.get("support", "N/A")
        resistance = sr.get("resistance", "N/A")

        lines.append(
            f"- {name}: Last={last}, Trend={trend}, {rsi_str}, {ma20_str}, "
            f"{macd_str}, BB=[{bb_lower}~{bb_upper}], "
            f"Support={support}, Resistance={resistance}"
        )

    return "\n".join(lines) if lines else "기술적 분석 데이터 없음"
