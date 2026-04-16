"""
shared/schema.py
AgentReport 표준 JSON 스키마 — 모든 에이전트가 이 클래스를 반환해야 한다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any, Optional


# ──────────────────────────────────────────────
# Enums
# ──────────────────────────────────────────────

class ReportType(str, Enum):
    DAILY   = "daily"
    WEEKLY  = "weekly"
    MONTHLY = "monthly"


class Sentiment(str, Enum):
    BULLISH  = "bullish"
    BEARISH  = "bearish"
    NEUTRAL  = "neutral"
    MIXED    = "mixed"


# ──────────────────────────────────────────────
# Sub-dataclasses
# ──────────────────────────────────────────────

@dataclass
class MarketOutlook:
    """시나리오별 시장 전망 (기본 / 강세 / 약세)"""
    base: str = ""
    bull: str = ""
    bear: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class InvestmentIdea:
    """개별 투자 아이디어"""
    ticker:      str   = ""          # 종목/자산 코드
    name:        str   = ""          # 종목/자산명
    direction:   str   = "long"      # long | short | neutral
    rationale:   str   = ""          # 근거 (1~2문장)
    time_horizon: str  = "1M"        # 1D / 1W / 1M / 3M / 1Y
    target_price: Optional[float] = None
    stop_loss:    Optional[float] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class KeySignal:
    """핵심 시그널 단위"""
    name:        str   = ""
    value:       Any   = None
    unit:        str   = ""
    change:      str   = ""          # e.g. "+2.3%", "-0.5pp"
    significance: str  = "medium"    # high | medium | low
    description: str   = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ──────────────────────────────────────────────
# Main Report Schema
# ──────────────────────────────────────────────

@dataclass
class AgentReport:
    """
    모든 에이전트의 표준 출력 스키마.
    BaseAgent.analyze() 의 반환값으로 사용된다.
    """

    # ── 식별 정보 ──
    agent_id:     str = ""           # e.g. "semiconductor", "fx"
    report_type:  ReportType = ReportType.DAILY
    timestamp:    str = field(default_factory=lambda: datetime.utcnow().isoformat())
    period:       str = ""           # e.g. "2026-04-01", "2026-W14", "2026-04"

    # ── 핵심 내용 ──
    summary:      list[str] = field(default_factory=list)   # 3줄 요약
    sentiment:    Sentiment = Sentiment.NEUTRAL
    confidence:   float = 0.5        # 0.0 ~ 1.0

    # ── 시그널 & 전망 ──
    key_signals:      list[KeySignal]      = field(default_factory=list)
    market_outlook:   MarketOutlook        = field(default_factory=MarketOutlook)
    investment_ideas: list[InvestmentIdea] = field(default_factory=list)
    risks:            list[str]            = field(default_factory=list)  # 리스크 목록

    # ── 텔레그램 발송용 ──
    telegram_summary: str = ""       # 300자 이내 간결 요약

    # ── 데이터 출처 ──
    raw_data_refs: list[str] = field(default_factory=list)  # e.g. ["FRED:T10Y2Y", "yfinance:NVDA"]

    # ── 원본 데이터 (옵션) ──
    raw_data: dict = field(default_factory=dict)

    # ──────────────────────────
    # 직렬화 / 역직렬화
    # ──────────────────────────

    def to_dict(self) -> dict:
        d = asdict(self)
        # Enum → str 변환
        d["report_type"] = self.report_type.value
        d["sentiment"]   = self.sentiment.value
        return d

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_dict(cls, d: dict) -> "AgentReport":
        d = dict(d)  # shallow copy

        # Enum 역변환
        if "report_type" in d:
            d["report_type"] = ReportType(d["report_type"])
        if "sentiment" in d:
            d["sentiment"] = Sentiment(d["sentiment"])

        # 중첩 객체 역변환
        if "market_outlook" in d and isinstance(d["market_outlook"], dict):
            d["market_outlook"] = MarketOutlook(**d["market_outlook"])
        if "key_signals" in d:
            d["key_signals"] = [
                KeySignal(**s) if isinstance(s, dict) else s
                for s in d["key_signals"]
            ]
        if "investment_ideas" in d:
            d["investment_ideas"] = [
                InvestmentIdea(**i) if isinstance(i, dict) else i
                for i in d["investment_ideas"]
            ]

        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @classmethod
    def from_json(cls, json_str: str) -> "AgentReport":
        return cls.from_dict(json.loads(json_str))

    # ──────────────────────────
    # 유틸리티
    # ──────────────────────────

    def validate(self) -> list[str]:
        """기본 유효성 검사. 오류 목록 반환 (없으면 빈 리스트)."""
        errors: list[str] = []
        if not self.agent_id:
            errors.append("agent_id is required")
        if not self.period:
            errors.append("period is required")
        if len(self.summary) == 0:
            errors.append("summary must have at least one line")
        if not 0.0 <= self.confidence <= 1.0:
            errors.append(f"confidence must be 0.0~1.0, got {self.confidence}")
        return errors

    def __repr__(self) -> str:
        return (
            f"<AgentReport agent_id={self.agent_id!r} "
            f"type={self.report_type.value} "
            f"sentiment={self.sentiment.value} "
            f"confidence={self.confidence:.2f}>"
        )
