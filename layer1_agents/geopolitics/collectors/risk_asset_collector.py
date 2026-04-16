"""
layer1_agents/geopolitics/collectors/risk_asset_collector.py
지정학 위험 연관 자산 가격 수집 (yfinance)
금, 원유, 방산주, 아시아 ETF, VIX 등
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Optional

import pandas as pd
import yfinance as yf

from layer1_agents.geopolitics.config.geo_config import (
    RISK_ASSETS,
    ALL_TICKERS,
    RISK_THRESHOLDS,
)

logger = logging.getLogger("agent.geopolitics.risk_asset")

# 수집 기간
PERIOD_MAP = {
    "daily":   "5d",
    "weekly":  "1mo",
    "monthly": "3mo",
}


class RiskAssetCollector:
    """지정학 관련 자산 가격 수집기"""

    def __init__(self, report_type: str = "daily"):
        self.report_type = report_type
        self.period = PERIOD_MAP.get(report_type, "5d")

    # ──────────────────────────────────────────────
    # 공개 메서드
    # ──────────────────────────────────────────────

    async def fetch_all(self) -> dict[str, Any]:
        """전체 지정학 관련 자산 수집"""
        logger.info(f"지정학 자산 수집 시작 — {len(ALL_TICKERS)}개 티커, period={self.period}")

        # yfinance는 동기 — 별도 스레드에서 실행
        raw_data = await asyncio.to_thread(self._fetch_yfinance)

        # 지정학 리스크 신호 감지
        signals = self._detect_risk_signals(raw_data)

        # 카테고리별 요약
        category_summary = self._build_category_summary(raw_data)

        logger.info(
            f"지정학 자산 수집 완료 — "
            f"수집 {len(raw_data)}종목, 시그널 {len(signals)}건"
        )

        return {
            "assets":           raw_data,
            "risk_signals":     signals,
            "category_summary": category_summary,
            "period":           self.period,
            "collected_at":     datetime.now().isoformat(),
        }

    # ──────────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────────

    def _fetch_yfinance(self) -> dict[str, dict]:
        """yfinance 일괄 다운로드"""
        try:
            raw = yf.download(
                tickers=ALL_TICKERS,
                period=self.period,
                interval="1d",
                group_by="ticker",
                auto_adjust=True,
                threads=True,
                progress=False,
            )
        except Exception as e:
            logger.error(f"yfinance 다운로드 실패: {e}")
            return {}

        results: dict[str, dict] = {}

        for ticker in ALL_TICKERS:
            try:
                if len(ALL_TICKERS) == 1:
                    df = raw
                else:
                    if ticker not in raw.columns.get_level_values(0):
                        continue
                    df = raw[ticker]

                if df is None or df.empty:
                    continue

                df = df.dropna(subset=["Close"])
                if len(df) < 2:
                    continue

                close_today = float(df["Close"].iloc[-1])
                close_prev  = float(df["Close"].iloc[-2])
                change_pct  = (close_today - close_prev) / close_prev * 100

                # 1주 변동 (가능한 경우)
                week_change_pct: Optional[float] = None
                if len(df) >= 6:
                    close_week_ago = float(df["Close"].iloc[-6])
                    if close_week_ago != 0:
                        week_change_pct = (close_today - close_week_ago) / close_week_ago * 100

                # 52주 고/저
                high_52w = float(df["Close"].max())
                low_52w  = float(df["Close"].min())

                results[ticker] = {
                    "ticker":           ticker,
                    "close":            round(close_today, 4),
                    "change_pct":       round(change_pct, 3),
                    "week_change_pct":  round(week_change_pct, 3) if week_change_pct else None,
                    "period_high":      round(high_52w, 4),
                    "period_low":       round(low_52w, 4),
                    "volume":           int(df["Volume"].iloc[-1]) if "Volume" in df.columns else None,
                }

            except Exception as e:
                logger.debug(f"티커 처리 실패 [{ticker}]: {e}")

        return results

    def _detect_risk_signals(self, assets: dict[str, dict]) -> list[dict]:
        """지정학 리스크 시그널 감지"""
        signals = []

        # VIX 급등
        vix = assets.get("^VIX", {})
        if vix:
            vix_level = vix.get("close", 0)
            vix_chg   = vix.get("change_pct", 0)
            if vix_level >= RISK_THRESHOLDS["vix_extreme"]:
                signals.append({
                    "signal":      "VIX_EXTREME",
                    "description": f"VIX 극단적 공포 수준: {vix_level:.1f}",
                    "severity":    "high",
                    "value":       vix_level,
                })
            elif vix_level >= RISK_THRESHOLDS["vix_high"]:
                signals.append({
                    "signal":      "VIX_HIGH",
                    "description": f"VIX 상승 경보: {vix_level:.1f} ({vix_chg:+.1f}%)",
                    "severity":    "medium",
                    "value":       vix_level,
                })

        # 금 급등 (안전자산 수요)
        gold = assets.get("GC=F", {}) or assets.get("GLD", {})
        if gold:
            gold_chg = gold.get("change_pct", 0)
            if gold_chg >= RISK_THRESHOLDS["gold_surge_pct"]:
                signals.append({
                    "signal":      "GOLD_SURGE",
                    "description": f"금 가격 급등 {gold_chg:+.2f}% — 안전자산 수요 증가",
                    "severity":    "medium",
                    "value":       gold_chg,
                })

        # 원유 급등 (공급 충격)
        oil = assets.get("CL=F", {})
        if oil:
            oil_chg = oil.get("change_pct", 0)
            if oil_chg >= RISK_THRESHOLDS["oil_surge_pct"]:
                signals.append({
                    "signal":      "OIL_SURGE",
                    "description": f"WTI 원유 급등 {oil_chg:+.2f}% — 중동 공급 리스크",
                    "severity":    "high",
                    "value":       oil_chg,
                })
            elif oil_chg <= -RISK_THRESHOLDS["oil_surge_pct"]:
                signals.append({
                    "signal":      "OIL_CRASH",
                    "description": f"WTI 원유 급락 {oil_chg:+.2f}% — 수요 위축 신호",
                    "severity":    "medium",
                    "value":       oil_chg,
                })

        # 방산주 급등
        defense_changes = []
        for ticker in ["ITA", "XAR", "LMT", "RTX"]:
            asset = assets.get(ticker, {})
            if asset:
                defense_changes.append(asset.get("change_pct", 0))
        if defense_changes:
            avg_defense = sum(defense_changes) / len(defense_changes)
            if avg_defense >= RISK_THRESHOLDS["defense_surge_pct"]:
                signals.append({
                    "signal":      "DEFENSE_SURGE",
                    "description": f"방산주 평균 {avg_defense:+.2f}% 급등 — 군사적 긴장 고조",
                    "severity":    "high",
                    "value":       avg_defense,
                })

        # 한국 ETF 급락 (한반도 리스크)
        ewy = assets.get("EWY", {})
        if ewy:
            ewy_chg = ewy.get("change_pct", 0)
            if ewy_chg <= RISK_THRESHOLDS["kor_drop_pct"]:
                signals.append({
                    "signal":      "KOREA_RISK",
                    "description": f"한국 ETF (EWY) 급락 {ewy_chg:+.2f}% — 한반도 긴장 반영",
                    "severity":    "high",
                    "value":       ewy_chg,
                })

        # 대만 ETF 급락 (양안 리스크)
        ewt = assets.get("EWT", {})
        if ewt:
            ewt_chg = ewt.get("change_pct", 0)
            if ewt_chg <= -2.0:
                signals.append({
                    "signal":      "TAIWAN_RISK",
                    "description": f"대만 ETF (EWT) 급락 {ewt_chg:+.2f}% — 양안 리스크",
                    "severity":    "high",
                    "value":       ewt_chg,
                })

        return signals

    def _build_category_summary(self, assets: dict[str, dict]) -> dict[str, Any]:
        """카테고리별 자산 성과 요약"""
        summary: dict[str, Any] = {}

        for category, asset_list in RISK_ASSETS.items():
            category_assets = []
            for asset_cfg in asset_list:
                ticker = asset_cfg["ticker"]
                data   = assets.get(ticker)
                if data:
                    category_assets.append({
                        "ticker":     ticker,
                        "name":       asset_cfg["name"],
                        "close":      data.get("close"),
                        "change_pct": data.get("change_pct"),
                    })

            if category_assets:
                changes = [a["change_pct"] for a in category_assets if a["change_pct"] is not None]
                avg_change = sum(changes) / len(changes) if changes else 0.0
                summary[category] = {
                    "assets":       category_assets,
                    "avg_change":   round(avg_change, 3),
                    "trend":        "up" if avg_change > 0.3 else ("down" if avg_change < -0.3 else "flat"),
                }

        return summary

    def build_market_snapshot_text(self, data: dict) -> str:
        """분석 프롬프트용 시장 스냅샷 텍스트"""
        lines = ["=== 지정학 관련 자산 현황 ===\n"]

        summary = data.get("category_summary", {})
        labels = {
            "safe_haven":  "🏆 안전자산",
            "energy":      "⚡ 에너지",
            "defense":     "🛡️ 방산",
            "asia":        "🌏 아시아",
            "volatility":  "📊 변동성(VIX)",
        }

        for cat, label in labels.items():
            cat_data = summary.get(cat, {})
            if not cat_data:
                continue
            avg = cat_data.get("avg_change", 0)
            sign = "+" if avg >= 0 else ""
            lines.append(f"{label} | 평균 {sign}{avg:.2f}%")
            for a in cat_data.get("assets", []):
                chg = a.get("change_pct") or 0
                lines.append(f"  {a['ticker']:6s} {a['name'][:20]:20s} {chg:+.2f}%")

        signals = data.get("risk_signals", [])
        if signals:
            lines.append("\n🚨 감지된 지정학 리스크 시그널:")
            for sig in signals:
                sev = sig.get("severity", "")
                icon = "🔴" if sev == "high" else "🟡"
                lines.append(f"  {icon} {sig['description']}")

        return "\n".join(lines)
