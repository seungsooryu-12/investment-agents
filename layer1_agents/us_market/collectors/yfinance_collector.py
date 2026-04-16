"""
layer1_agents/us_market/collectors/yfinance_collector.py
yfinance 기반 미국 주식시장 데이터 비동기 수집기.

수집 항목:
    1. 주요 지수 (S&P500, NASDAQ, DOW, Russell2000)
    2. 변동성 지표 (VIX, VIX3M, VVIX, SKEW)
    3. 섹터 ETF 11개 (XLK ~ XLC) — 섹터 로테이션 분석
    4. 매그니피센트 7 개별 주가
    5. 시가총액 20위 (Mag7 제외) 개별 주가
    6. 시장 폭 및 유동성 지표 (RSP, HYG, LQD, ^TNX 등)

추세 기간:
    - trend_1d:  전일 대비 변동률 (change_pct)
    - trend_5d:  5일 누적 수익률
    - trend_20d: 20일 누적 수익률
    - trend_1y:  1년 누적 수익률 (52주 시작가 대비)
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import yfinance as yf

from layer1_agents.us_market.config.us_market_config import (
    INDEX_TICKERS,
    VOLATILITY_TICKERS,
    SECTOR_TICKERS,
    MAG7_TICKERS,
    TOP20_EX_MAG7_TICKERS,
    BREADTH_TICKERS,
    PERIOD_MAP,
    VOLATILITY_THRESHOLD_PCT,
    VIX_FEAR_THRESHOLD,
    VIX_PANIC_THRESHOLD,
    SECTOR_ROTATION_THRESHOLD_PCT,
)

logger = logging.getLogger("agent.us_market.yfinance")


# ──────────────────────────────────────────────
# 데이터 클래스
# ──────────────────────────────────────────────

@dataclass
class TickerData:
    """단일 티커 스냅샷"""
    symbol:       str
    name:         str
    close:        float
    prev_close:   float
    change:       float
    change_pct:   float          # 1일 변동률(%)
    high:         float
    low:          float
    volume:       float
    week_52_high: float
    week_52_low:  float
    trend_5d:     float          # 5일 누적 수익률(%)
    trend_20d:    float          # 20일 누적 수익률(%)
    trend_1y:     float          # 1년 누적 수익률(%)
    is_large_move: bool          # 변동률 임계값 초과 여부


@dataclass
class SectorSnapshot:
    """섹터 로테이션 스냅샷"""
    sectors: list[TickerData] = field(default_factory=list)
    top_sector:      str = ""
    bottom_sector:   str = ""
    rotation_signal: str = ""    # defensive / offensive / neutral


@dataclass
class USMarketSnapshot:
    """미국 주식시장 전체 스냅샷"""
    timestamp:       str
    indices:         list[TickerData]  = field(default_factory=list)
    volatility:      list[TickerData]  = field(default_factory=list)
    sectors:         list[TickerData]  = field(default_factory=list)
    mag7:            list[TickerData]  = field(default_factory=list)
    top20:           list[TickerData]  = field(default_factory=list)  # Mag7 제외 시총 20위
    breadth:         list[TickerData]  = field(default_factory=list)
    sector_snapshot: SectorSnapshot    = field(default_factory=SectorSnapshot)
    alerts:          list[str]         = field(default_factory=list)
    vix_level:       float = 0.0
    vix_regime:      str   = "normal"  # low / normal / elevated / fear / panic
    market_breadth_score: float = 0.0  # -1.0 ~ +1.0


# ──────────────────────────────────────────────
# 수집기
# ──────────────────────────────────────────────

class USMarketYfinanceCollector:
    """yfinance 기반 미국 주식시장 데이터 비동기 수집기"""

    def __init__(self, report_type: str = "daily"):
        self.report_type = report_type
        self.period = PERIOD_MAP.get(report_type, "5d")

    async def fetch_all(self) -> dict[str, Any]:
        """전체 데이터 수집 → dict 반환"""
        loop = asyncio.get_running_loop()
        snapshot = await loop.run_in_executor(None, self._collect_sync)
        return {
            "snapshot":      self._snapshot_to_dict(snapshot),
            "analysis_text": self._to_analysis_text(snapshot),
            "alerts":        snapshot.alerts,
            "vix_level":     snapshot.vix_level,
            "vix_regime":    snapshot.vix_regime,
            "market_breadth_score": snapshot.market_breadth_score,
        }

    # ── 동기 수집 로직 ──────────────────────────

    def _collect_sync(self) -> USMarketSnapshot:
        snapshot = USMarketSnapshot(
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M KST")
        )
        self._collect_group(snapshot.indices,    INDEX_TICKERS,           "지수")
        self._collect_group(snapshot.volatility, VOLATILITY_TICKERS,      "변동성")
        self._collect_group(snapshot.sectors,    SECTOR_TICKERS,          "섹터")
        self._collect_group(snapshot.mag7,       MAG7_TICKERS,            "Mag7")
        self._collect_group(snapshot.top20,      TOP20_EX_MAG7_TICKERS,   "TOP20")
        self._collect_group(snapshot.breadth,    BREADTH_TICKERS,         "시장폭")
        self._build_sector_snapshot(snapshot)
        self._set_vix_regime(snapshot)
        self._calculate_breadth_score(snapshot)
        self._detect_alerts(snapshot)
        logger.info(
            f"yfinance 수집 완료: 지수 {len(snapshot.indices)}개, "
            f"섹터 {len(snapshot.sectors)}개, Mag7 {len(snapshot.mag7)}개, "
            f"TOP20 {len(snapshot.top20)}개"
        )
        return snapshot

    def _collect_group(
        self,
        target: list[TickerData],
        ticker_map: dict[str, str],
        group_name: str,
    ) -> None:
        for name, symbol in ticker_map.items():
            try:
                data = self._fetch_ticker(symbol, name)
                if data:
                    target.append(data)
            except Exception as e:
                logger.warning(f"[{group_name}] {name}({symbol}) 수집 실패: {e}")

    def _fetch_ticker(self, symbol: str, name: str) -> Optional[TickerData]:
        tk = yf.Ticker(symbol)
        hist_5d = tk.history(period="5d")
        if hist_5d.empty or len(hist_5d) < 2:
            logger.warning(f"{symbol}: 데이터 부족 (rows={len(hist_5d)})")
            return None

        close      = float(hist_5d["Close"].iloc[-1])
        prev_close = float(hist_5d["Close"].iloc[-2])
        change     = close - prev_close
        change_pct = (change / prev_close) * 100 if prev_close else 0.0
        high       = float(hist_5d["High"].iloc[-1])
        low        = float(hist_5d["Low"].iloc[-1])
        volume     = float(hist_5d["Volume"].iloc[-1]) if "Volume" in hist_5d.columns else 0.0

        # 1년 데이터 (52주 고/저 + trend_1y + trend_20d 계산에 재사용)
        hist_1y = None
        week_52_high, week_52_low = high, low
        trend_1y  = 0.0
        trend_20d = 0.0
        trend_5d  = 0.0

        try:
            hist_1y = tk.history(period="1y")
            if not hist_1y.empty:
                week_52_high = float(hist_1y["High"].max())
                week_52_low  = float(hist_1y["Low"].min())
                # 1년 추세: 52주 전 첫 거래일 종가 대비
                price_1y_ago = float(hist_1y["Close"].iloc[0])
                trend_1y = (close - price_1y_ago) / price_1y_ago * 100 if price_1y_ago else 0.0
                # 20일 추세: 1년 데이터에서 최근 20 거래일 전 종가 대비
                if len(hist_1y) >= 20:
                    price_20d_ago = float(hist_1y["Close"].iloc[-20])
                    trend_20d = (close - price_20d_ago) / price_20d_ago * 100 if price_20d_ago else 0.0
        except Exception as e:
            logger.warning(f"{symbol} 1y 데이터 수집 실패: {e}")

        # 5일 추세: 5d 히스토리에서 가장 오래된 종가 대비
        if len(hist_5d) >= 2:
            price_5d_ago = float(hist_5d["Close"].iloc[0])
            trend_5d = (close - price_5d_ago) / price_5d_ago * 100 if price_5d_ago else 0.0

        return TickerData(
            symbol=symbol,
            name=name,
            close=round(close, 4),
            prev_close=round(prev_close, 4),
            change=round(change, 4),
            change_pct=round(change_pct, 4),
            high=round(high, 4),
            low=round(low, 4),
            volume=round(volume, 0),
            week_52_high=round(week_52_high, 4),
            week_52_low=round(week_52_low, 4),
            trend_5d=round(trend_5d, 4),
            trend_20d=round(trend_20d, 4),
            trend_1y=round(trend_1y, 4),
            is_large_move=abs(change_pct) >= VOLATILITY_THRESHOLD_PCT,
        )

    # ── 섹터 로테이션 분석 ──────────────────────

    def _build_sector_snapshot(self, snapshot: USMarketSnapshot) -> None:
        if not snapshot.sectors:
            return
        sorted_sectors = sorted(snapshot.sectors, key=lambda s: s.change_pct, reverse=True)
        top    = sorted_sectors[0]
        bottom = sorted_sectors[-1]

        DEFENSIVE = {"헬스케어", "필수소비재", "유틸리티", "부동산"}
        OFFENSIVE = {"기술", "임의소비재", "금융", "에너지", "산업재"}

        top_3_names    = {s.name for s in sorted_sectors[:3]}
        bottom_3_names = {s.name for s in sorted_sectors[-3:]}

        offensive_leading = bool(top_3_names & OFFENSIVE)
        defensive_leading = bool(top_3_names & DEFENSIVE)
        defensive_lagging = bool(bottom_3_names & DEFENSIVE)
        offensive_lagging = bool(bottom_3_names & OFFENSIVE)

        if offensive_leading and not defensive_leading:
            rotation_signal = "offensive"
        elif defensive_leading and not offensive_leading:
            rotation_signal = "defensive"
        elif defensive_lagging and not offensive_lagging:
            rotation_signal = "offensive"
        else:
            rotation_signal = "neutral"

        snapshot.sector_snapshot = SectorSnapshot(
            sectors=sorted_sectors,
            top_sector=top.name,
            bottom_sector=bottom.name,
            rotation_signal=rotation_signal,
        )

    # ── VIX 레짐 분류 ──────────────────────────

    def _set_vix_regime(self, snapshot: USMarketSnapshot) -> None:
        vix_data = next((v for v in snapshot.volatility if v.symbol == "^VIX"), None)
        if not vix_data:
            return
        vix = vix_data.close
        snapshot.vix_level = vix
        if vix < 15:
            snapshot.vix_regime = "low"
        elif vix < VIX_FEAR_THRESHOLD:
            snapshot.vix_regime = "normal"
        elif vix < VIX_PANIC_THRESHOLD:
            snapshot.vix_regime = "elevated"
        else:
            snapshot.vix_regime = "panic"

    # ── 시장 폭 점수 ────────────────────────────

    def _calculate_breadth_score(self, snapshot: USMarketSnapshot) -> None:
        up, down = 0, 0
        for item in snapshot.indices + snapshot.breadth:
            if item.change_pct > 0:
                up += 1
            elif item.change_pct < 0:
                down += 1
        total = up + down
        snapshot.market_breadth_score = round((up - down) / total, 3) if total else 0.0

    # ── 알림 감지 ────────────────────────────────

    def _detect_alerts(self, snapshot: USMarketSnapshot) -> None:
        for idx in snapshot.indices:
            if idx.is_large_move:
                direction = "급등" if idx.change_pct > 0 else "급락"
                snapshot.alerts.append(
                    f"🚨 {idx.name}({idx.symbol}) {direction}: {idx.change_pct:+.2f}% → {idx.close:,.0f}"
                )
            if idx.close >= idx.week_52_high * 0.99:
                snapshot.alerts.append(
                    f"📈 {idx.name} 52주 최고가 근접: {idx.close:,.0f} (최고 {idx.week_52_high:,.0f})"
                )
            elif idx.close <= idx.week_52_low * 1.01:
                snapshot.alerts.append(
                    f"📉 {idx.name} 52주 최저가 근접: {idx.close:,.0f} (최저 {idx.week_52_low:,.0f})"
                )

        if snapshot.vix_level >= VIX_PANIC_THRESHOLD:
            snapshot.alerts.append(
                f"🔴 VIX 패닉 수준: {snapshot.vix_level:.1f} (임계값 {VIX_PANIC_THRESHOLD})"
            )
        elif snapshot.vix_level >= VIX_FEAR_THRESHOLD:
            snapshot.alerts.append(
                f"🟠 VIX 공포 수준: {snapshot.vix_level:.1f} (임계값 {VIX_FEAR_THRESHOLD})"
            )

        sr = snapshot.sector_snapshot
        if sr.rotation_signal == "defensive":
            snapshot.alerts.append(
                f"🛡️ 섹터 로테이션: 방어적 (상위: {sr.top_sector}, 하위: {sr.bottom_sector})"
            )
        elif sr.rotation_signal == "offensive":
            snapshot.alerts.append(
                f"⚔️ 섹터 로테이션: 공격적 (상위: {sr.top_sector}, 하위: {sr.bottom_sector})"
            )

        mag7_down = [m for m in snapshot.mag7 if m.change_pct < -2.0]
        if len(mag7_down) >= 4:
            names = ", ".join(m.name for m in mag7_down)
            snapshot.alerts.append(
                f"⚠️ Mag7 동반 약세 ({len(mag7_down)}종목 -2% 이하): {names}"
            )

    # ── 직렬화 ──────────────────────────────────

    def _snapshot_to_dict(self, snapshot: USMarketSnapshot) -> dict:
        def ticker_to_dict(t: TickerData) -> dict:
            return {
                "symbol":        t.symbol,
                "name":          t.name,
                "close":         t.close,
                "prev_close":    t.prev_close,
                "change":        t.change,
                "change_pct":    t.change_pct,
                "high":          t.high,
                "low":           t.low,
                "volume":        t.volume,
                "week_52_high":  t.week_52_high,
                "week_52_low":   t.week_52_low,
                "trend_5d":      t.trend_5d,
                "trend_20d":     t.trend_20d,
                "trend_1y":      t.trend_1y,
                "is_large_move": t.is_large_move,
            }

        return {
            "timestamp":    snapshot.timestamp,
            "indices":      [ticker_to_dict(t) for t in snapshot.indices],
            "volatility":   [ticker_to_dict(t) for t in snapshot.volatility],
            "sectors":      [ticker_to_dict(t) for t in snapshot.sectors],
            "mag7":         [ticker_to_dict(t) for t in snapshot.mag7],
            "top20":        [ticker_to_dict(t) for t in snapshot.top20],
            "breadth":      [ticker_to_dict(t) for t in snapshot.breadth],
            "sector_rotation": {
                "top_sector":    snapshot.sector_snapshot.top_sector,
                "bottom_sector": snapshot.sector_snapshot.bottom_sector,
                "signal":        snapshot.sector_snapshot.rotation_signal,
                "ranked":        [
                    {
                        "name":       s.name,
                        "change_pct": s.change_pct,
                        "trend_20d":  s.trend_20d,
                        "trend_1y":   s.trend_1y,
                    }
                    for s in snapshot.sector_snapshot.sectors
                ],
            },
            "vix_level":    snapshot.vix_level,
            "vix_regime":   snapshot.vix_regime,
            "market_breadth_score": snapshot.market_breadth_score,
        }

    def _to_analysis_text(self, snapshot: USMarketSnapshot) -> str:
        lines = [f"# 미국 주식시장 스냅샷 ({snapshot.timestamp})\n"]

        # 지수 (1일/5일/20일/1년)
        lines.append("## 주요 지수")
        lines.append(f"{'지수':<14} {'종가':>12} {'1일':>9} {'5일':>9} {'20일':>9} {'1년':>9}")
        lines.append("-" * 68)
        for idx in snapshot.indices:
            lines.append(
                f"{idx.name:<14} {idx.close:>12,.2f}"
                f" {idx.change_pct:>+8.2f}%"
                f" {idx.trend_5d:>+8.2f}%"
                f" {idx.trend_20d:>+8.2f}%"
                f" {idx.trend_1y:>+8.2f}%"
            )

        # VIX
        lines.append(f"\n## 변동성 (VIX 레짐: {snapshot.vix_regime.upper()})")
        for v in snapshot.volatility:
            lines.append(f"- {v.name}({v.symbol}): {v.close:.2f} ({v.change_pct:+.2f}%)")

        # 섹터 로테이션 (1일/5일/20일/1년)
        sr = snapshot.sector_snapshot
        lines.append(f"\n## 섹터 로테이션 — 신호: {sr.rotation_signal.upper()}")
        lines.append(f"{'섹터':<12} {'1일':>9} {'5일':>9} {'20일':>9} {'1년':>9}")
        lines.append("-" * 48)
        for s in snapshot.sector_snapshot.sectors:
            lines.append(
                f"{s.name:<12}"
                f" {s.change_pct:>+8.2f}%"
                f" {s.trend_5d:>+8.2f}%"
                f" {s.trend_20d:>+8.2f}%"
                f" {s.trend_1y:>+8.2f}%"
            )

        # Mag7 (1일/20일/1년)
        lines.append("\n## 매그니피센트 7")
        lines.append(f"{'종목':<12} {'종가':>10} {'1일':>9} {'20일':>9} {'1년':>9}")
        lines.append("-" * 52)
        for m in snapshot.mag7:
            lines.append(
                f"{m.name:<12} ${m.close:>9.2f}"
                f" {m.change_pct:>+8.2f}%"
                f" {m.trend_20d:>+8.2f}%"
                f" {m.trend_1y:>+8.2f}%"
            )

        # TOP20 (Mag7 제외)
        lines.append("\n## 시가총액 20위 (Mag7 제외)")
        lines.append(f"{'종목':<14} {'종가':>10} {'1일':>9} {'20일':>9} {'1년':>9}")
        lines.append("-" * 54)
        for t in snapshot.top20:
            lines.append(
                f"{t.name:<14} ${t.close:>9.2f}"
                f" {t.change_pct:>+8.2f}%"
                f" {t.trend_20d:>+8.2f}%"
                f" {t.trend_1y:>+8.2f}%"
            )

        # 시장 폭
        lines.append(f"\n## 시장 폭 지표 (종합 점수: {snapshot.market_breadth_score:+.2f})")
        for b in snapshot.breadth:
            lines.append(f"- {b.name}({b.symbol}): {b.close:.4f} ({b.change_pct:+.2f}%)")

        # 알림
        if snapshot.alerts:
            lines.append("\n## ⚠️ 감지된 주요 시그널")
            for a in snapshot.alerts:
                lines.append(f"- {a}")

        return "\n".join(lines)
