"""
layer1_agents/fx/collectors/cross_validator.py
Finnhub + Alpha Vantage 교차검증 (비동기 래퍼)
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Optional

try:
    import requests as _requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

from layer1_agents.fx.config.fx_config import (
    FINNHUB_PAIRS, ALPHA_VANTAGE_PAIRS, CROSS_VALIDATION_THRESHOLD_PCT,
)

logger = logging.getLogger("agent.fx.cross_validator")


@dataclass
class ValidationResult:
    pair: str
    yfinance_price: float
    finnhub_price: Optional[float] = None
    alpha_vantage_price: Optional[float] = None
    finnhub_diff_pct: Optional[float] = None
    alpha_vantage_diff_pct: Optional[float] = None
    is_validated: bool = True
    flags: list[str] = field(default_factory=list)


@dataclass
class CrossValidationReport:
    results: list[ValidationResult] = field(default_factory=list)
    finnhub_available: bool = False
    alpha_vantage_available: bool = False
    total_flags: int = 0


class CrossValidator:

    def __init__(self):
        self.finnhub_key       = os.getenv("FINNHUB_API_KEY", "")
        self.alpha_vantage_key = os.getenv("ALPHA_VANTAGE_API_KEY", "")
        self.threshold         = CROSS_VALIDATION_THRESHOLD_PCT

    async def validate_async(self, currencies: list[dict]) -> dict[str, Any]:
        """비동기 교차검증 → dict 반환"""
        loop = asyncio.get_running_loop()
        report = await loop.run_in_executor(
            None, self._validate_sync, currencies
        )
        return {
            "available": {
                "finnhub":        report.finnhub_available,
                "alpha_vantage":  report.alpha_vantage_available,
            },
            "total_flags": report.total_flags,
            "report_text": self._to_text(report),
            "results": [
                {
                    "pair":       r.pair,
                    "is_validated": r.is_validated,
                    "flags":      r.flags,
                }
                for r in report.results
            ],
        }

    def _validate_sync(self, currencies: list[dict]) -> CrossValidationReport:
        report = CrossValidationReport()
        finnhub_data: dict = {}
        alpha_data: dict   = {}

        with ThreadPoolExecutor(max_workers=2) as ex:
            futures = {}
            if self.finnhub_key:
                futures[ex.submit(self._fetch_all_finnhub)] = "finnhub"
            if self.alpha_vantage_key:
                futures[ex.submit(self._fetch_all_alpha_vantage)] = "alpha"

            for future in as_completed(futures, timeout=30):
                source = futures[future]
                try:
                    result = future.result()
                    if source == "finnhub":
                        finnhub_data = result
                        report.finnhub_available = bool(result)
                    else:
                        alpha_data = result
                        report.alpha_vantage_available = bool(result)
                except Exception as e:
                    logger.warning(f"{source} 수집 실패: {e}")

        for c in currencies:
            pair     = c["pair"]
            yf_price = c["close"]
            vr = ValidationResult(pair=pair, yfinance_price=yf_price)

            if pair in finnhub_data and finnhub_data[pair]:
                fh = finnhub_data[pair]
                vr.finnhub_price     = fh
                vr.finnhub_diff_pct  = self._diff_pct(yf_price, fh)
                if abs(vr.finnhub_diff_pct) > self.threshold:
                    vr.flags.append(f"Finnhub 불일치: {fh:.4f} ({vr.finnhub_diff_pct:+.3f}%)")

            if pair in alpha_data and alpha_data[pair]:
                av = alpha_data[pair]
                vr.alpha_vantage_price    = av
                vr.alpha_vantage_diff_pct = self._diff_pct(yf_price, av)
                if abs(vr.alpha_vantage_diff_pct) > self.threshold:
                    vr.flags.append(f"AlphaVantage 불일치: {av:.4f} ({vr.alpha_vantage_diff_pct:+.3f}%)")

            if len(vr.flags) >= 2:
                vr.is_validated = False

            report.results.append(vr)

        report.total_flags = sum(len(r.flags) for r in report.results)
        return report

    def _fetch_all_finnhub(self) -> dict:
        if not HAS_REQUESTS or not self.finnhub_key:
            return {}
        results = {}
        for pair, symbol in FINNHUB_PAIRS.items():
            try:
                resp = _requests.get(
                    "https://finnhub.io/api/v1/quote",
                    params={"symbol": symbol, "token": self.finnhub_key},
                    timeout=10,
                )
                price = resp.json().get("c", 0)
                results[pair] = round(price, 4) if price else None
            except Exception as e:
                logger.warning(f"Finnhub {pair}: {e}")
                results[pair] = None
            time.sleep(0.1)
        return results

    def _fetch_all_alpha_vantage(self) -> dict:
        if not HAS_REQUESTS or not self.alpha_vantage_key:
            return {}
        results = {}
        for pair, (frm, to) in ALPHA_VANTAGE_PAIRS.items():
            try:
                resp = _requests.get(
                    "https://www.alphavantage.co/query",
                    params={
                        "function": "CURRENCY_EXCHANGE_RATE",
                        "from_currency": frm,
                        "to_currency": to,
                        "apikey": self.alpha_vantage_key,
                    },
                    timeout=10,
                )
                rate = resp.json().get("Realtime Currency Exchange Rate", {}).get("5. Exchange Rate")
                results[pair] = round(float(rate), 4) if rate else None
            except Exception as e:
                logger.warning(f"AlphaVantage {pair}: {e}")
                results[pair] = None
            time.sleep(1.5)
        return results

    @staticmethod
    def _diff_pct(base: float, compare: float) -> float:
        if base == 0:
            return 0.0
        return round(((compare - base) / base) * 100, 4)

    def _to_text(self, report: CrossValidationReport) -> str:
        lines = [
            "## 🔍 교차검증 결과",
            f"- Finnhub: {'✅ 연결' if report.finnhub_available else '❌ 미연결'}",
            f"- Alpha Vantage: {'✅ 연결' if report.alpha_vantage_available else '❌ 미연결'}",
            f"- 검증 플래그: {report.total_flags}건",
        ]
        flagged = [r for r in report.results if r.flags]
        if flagged:
            lines.append("\n### ⚠️ 불일치 상세")
            for vr in flagged:
                for flag in vr.flags:
                    lines.append(f"- {vr.pair}: {flag}")
        return "\n".join(lines)
