"""
layer1_agents/fx/collectors/yfinance_collector.py
yfinance 기반 환율·지표 데이터 비동기 수집
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import yfinance as yf

from layer1_agents.fx.config.fx_config import (
    CURRENCY_PAIRS, INDICES, VOLATILITY_THRESHOLD_PCT, PERIOD_MAP,
)

logger = logging.getLogger("agent.fx.yfinance")


# ──────────────────────────────────────────────
# 데이터 클래스
# ──────────────────────────────────────────────

@dataclass
class CurrencyData:
    pair: str
    close: float
    prev_close: float
    change: float
    change_pct: float
    high: float
    low: float
    week_52_high: float
    week_52_low: float
    is_anomaly: bool
    trend_5d: float
    trend_20d: float


@dataclass
class IndexData:
    name: str
    value: float
    prev_value: float
    change_pct: float


@dataclass
class FXSnapshot:
    timestamp: str
    currencies: list[CurrencyData] = field(default_factory=list)
    indices: list[IndexData]       = field(default_factory=list)
    anomalies: list[str]           = field(default_factory=list)
    news_headlines: list[str]      = field(default_factory=list)


# ──────────────────────────────────────────────
# 수집기
# ──────────────────────────────────────────────

class FXYfinanceCollector:
    """yfinance 기반 환율 데이터 비동기 수집기"""

    def __init__(self, report_type: str = "daily"):
        self.report_type = report_type
        self.period = PERIOD_MAP.get(report_type, "5d")

    async def fetch_all(self) -> dict[str, Any]:
        """전체 데이터 수집 → dict 반환"""
        loop = asyncio.get_running_loop()   # Python 3.10+ 권장 (실행 중인 루프 직접 참조)
        snapshot = await loop.run_in_executor(None, self._collect_sync)
        return {
            "snapshot":        self._snapshot_to_dict(snapshot),
            "analysis_text":   self._to_analysis_text(snapshot),
            "anomalies":       snapshot.anomalies,
            "news_headlines":  snapshot.news_headlines,
        }

    # ── 동기 수집 로직 ──────────────────────────

    def _collect_sync(self) -> FXSnapshot:
        snapshot = FXSnapshot(
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M KST")
        )
        self._collect_currencies(snapshot)
        self._collect_indices(snapshot)
        self._detect_anomalies(snapshot)
        self._collect_news(snapshot)
        logger.info(
            f"yfinance 수집 완료: 통화쌍 {len(snapshot.currencies)}개, "
            f"지표 {len(snapshot.indices)}개"
        )
        return snapshot

    def _collect_currencies(self, snapshot: FXSnapshot):
        for pair_name, ticker in CURRENCY_PAIRS.items():
            try:
                data = self._fetch_currency(pair_name, ticker)
                if data:
                    snapshot.currencies.append(data)
            except Exception as e:
                logger.warning(f"{pair_name} 수집 실패: {e}")

    def _fetch_currency(self, pair_name: str, ticker: str) -> Optional[CurrencyData]:
        tk = yf.Ticker(ticker)
        hist = tk.history(period="5d")
        if hist.empty or len(hist) < 2:
            logger.warning(f"{pair_name}: 데이터 부족")
            return None

        close      = hist["Close"].iloc[-1]
        prev_close = hist["Close"].iloc[-2]
        change     = close - prev_close
        change_pct = (change / prev_close) * 100
        high = hist["High"].iloc[-1]
        low  = hist["Low"].iloc[-1]

        # 52주 데이터
        hist_1y = tk.history(period="1y")
        week_52_high = hist_1y["High"].max() if not hist_1y.empty else high
        week_52_low  = hist_1y["Low"].min()  if not hist_1y.empty else low

        # 추세
        hist_20d = tk.history(period="1mo")
        trend_5d  = ((close - hist["Close"].iloc[0])   / hist["Close"].iloc[0] * 100) if len(hist) >= 2  else 0.0
        trend_20d = ((close - hist_20d["Close"].iloc[0]) / hist_20d["Close"].iloc[0] * 100) if len(hist_20d) >= 20 else 0.0

        return CurrencyData(
            pair=pair_name,
            close=round(close, 4),
            prev_close=round(prev_close, 4),
            change=round(change, 4),
            change_pct=round(change_pct, 4),
            high=round(high, 4),
            low=round(low, 4),
            week_52_high=round(week_52_high, 4),
            week_52_low=round(week_52_low, 4),
            is_anomaly=abs(change_pct) >= VOLATILITY_THRESHOLD_PCT,
            trend_5d=round(trend_5d, 4),
            trend_20d=round(trend_20d, 4),
        )

    def _collect_indices(self, snapshot: FXSnapshot):
        for name, ticker in INDICES.items():
            try:
                tk = yf.Ticker(ticker)
                hist = tk.history(period="5d")
                if hist.empty or len(hist) < 2:
                    continue
                value      = hist["Close"].iloc[-1]
                prev_value = hist["Close"].iloc[-2]
                change_pct = (value - prev_value) / prev_value * 100
                snapshot.indices.append(IndexData(
                    name=name,
                    value=round(value, 4),
                    prev_value=round(prev_value, 4),
                    change_pct=round(change_pct, 4),
                ))
            except Exception as e:
                logger.warning(f"지표 {name} 수집 실패: {e}")

    def _detect_anomalies(self, snapshot: FXSnapshot):
        for c in snapshot.currencies:
            if c.is_anomaly:
                direction = "급등" if c.change_pct > 0 else "급락"
                snapshot.anomalies.append(
                    f"🚨 {c.pair} {direction}: {c.change_pct:+.2f}% (종가 {c.close})"
                )
            if c.close >= c.week_52_high * 0.99:
                snapshot.anomalies.append(
                    f"📈 {c.pair} 52주 최고가 근접: {c.close} (최고 {c.week_52_high})"
                )
            elif c.close <= c.week_52_low * 1.01:
                snapshot.anomalies.append(
                    f"📉 {c.pair} 52주 최저가 근접: {c.close} (최저 {c.week_52_low})"
                )
        for idx in snapshot.indices:
            if idx.name == "DXY" and abs(idx.change_pct) >= 0.5:
                direction = "강세" if idx.change_pct > 0 else "약세"
                snapshot.anomalies.append(
                    f"💵 달러 인덱스 {direction}: {idx.change_pct:+.2f}% → {idx.value}"
                )

    def _collect_news(self, snapshot: FXSnapshot):
        seen: set[str] = set()
        for ticker in ["KRW=X", "DX-Y.NYB"]:
            try:
                tk = yf.Ticker(ticker)
                news = tk.news or []
                for item in news[:5]:
                    title = item.get("title", "")
                    if title and title not in seen:
                        seen.add(title)
                        pub = item.get("publisher", "")
                        snapshot.news_headlines.append(f"[{pub}] {title}")
            except Exception:
                pass

    # ── 직렬화 ──────────────────────────────────

    def _snapshot_to_dict(self, snapshot: FXSnapshot) -> dict:
        return {
            "timestamp": snapshot.timestamp,
            "currencies": [
                {
                    "pair": c.pair, "close": c.close, "prev_close": c.prev_close,
                    "change": c.change, "change_pct": c.change_pct,
                    "high": c.high, "low": c.low,
                    "week_52_high": c.week_52_high, "week_52_low": c.week_52_low,
                    "is_anomaly": c.is_anomaly, "trend_5d": c.trend_5d, "trend_20d": c.trend_20d,
                }
                for c in snapshot.currencies
            ],
            "indices": [
                {"name": i.name, "value": i.value,
                 "prev_value": i.prev_value, "change_pct": i.change_pct}
                for i in snapshot.indices
            ],
        }

    def _to_analysis_text(self, snapshot: FXSnapshot) -> str:
        lines = [f"# 환율 데이터 스냅샷 ({snapshot.timestamp})\n"]
        lines.append("## 주요 통화 현황")
        lines.append(f"{'통화쌍':<12} {'종가':>12} {'변동률':>10} {'5일추세':>10} {'20일추세':>10}")
        lines.append("-" * 60)
        for c in snapshot.currencies:
            lines.append(
                f"{c.pair:<12} {c.close:>12.4f} {c.change_pct:>+9.2f}% "
                f"{c.trend_5d:>+9.2f}% {c.trend_20d:>+9.2f}%"
            )
        lines.append("\n## 주요 지표")
        for idx in snapshot.indices:
            lines.append(f"- {idx.name}: {idx.value:.4f} ({idx.change_pct:+.2f}%)")
        if snapshot.anomalies:
            lines.append("\n## 감지된 특이사항")
            for a in snapshot.anomalies:
                lines.append(f"- {a}")
        if snapshot.news_headlines:
            lines.append("\n## 관련 뉴스 헤드라인")
            for n in snapshot.news_headlines[:8]:
                lines.append(f"- {n}")
        return "\n".join(lines)
