"""
shared/base_agent.py
모든 Layer-1 에이전트의 추상 기반 클래스 (ABC).

구현 방법:
    class MyAgent(BaseAgent):
        async def fetch_data(self) -> dict:
            ...
        async def analyze(self, raw_data: dict) -> AgentReport:
            ...
"""

from __future__ import annotations

import asyncio
import traceback
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

from shared.schema import AgentReport, ReportType, Sentiment
from shared.utils import (
    get_logger,
    get_output_path,
    period_label,
    save_report_json,
    now_iso,
)


class BaseAgent(ABC):
    """
    모든 Layer-1 에이전트의 추상 부모 클래스.

    하위 클래스는 다음 두 메서드만 구현하면 된다:
        - fetch_data()  → dict
        - analyze(raw_data) → AgentReport

    run(report_type) 을 호출하면 수집 → 분석 → 저장 → 텔레그램 파이프라인이 자동 실행된다.
    """

    # 하위 클래스에서 반드시 지정
    AGENT_ID: str = "base"

    def __init__(self, agent_id: Optional[str] = None) -> None:
        self.agent_id = agent_id or self.AGENT_ID
        self.logger   = get_logger(f"agent.{self.agent_id}")
        self._last_report: Optional[AgentReport] = None

    # ──────────────────────────────────────────────
    # 추상 메서드 (하위 클래스에서 구현 필수)
    # ──────────────────────────────────────────────

    @abstractmethod
    async def fetch_data(self) -> dict:
        """
        외부 API·크롤링 등을 통해 원시 데이터를 수집한다.
        반환값은 analyze() 의 raw_data 인자로 전달된다.
        모든 외부 호출은 try/except 로 감싸고 로깅해야 한다.
        """
        ...

    @abstractmethod
    async def analyze(self, raw_data: dict) -> AgentReport:
        """
        raw_data 를 받아 Claude API 등으로 분석하고 AgentReport 를 반환한다.
        반환하기 전에 report.validate() 를 호출해 필수 필드를 검증하는 것을 권장한다.
        """
        ...

    # ──────────────────────────────────────────────
    # 공통 파이프라인 메서드
    # ──────────────────────────────────────────────

    async def run(
        self,
        report_type: str = "daily",
        send_telegram: bool = True,
    ) -> Optional[AgentReport]:
        """
        전체 파이프라인 실행:
            1. fetch_data()
            2. analyze(raw_data)
            3. 결과 저장 (JSON)
            4. 텔레그램 전송 (선택)

        성공 시 AgentReport 반환, 실패 시 None 반환.
        """
        self.logger.info(
            f"[{self.agent_id}] run() 시작 — report_type={report_type}"
        )
        report: Optional[AgentReport] = None

        # ── 1. 데이터 수집 ──
        try:
            self.logger.info(f"[{self.agent_id}] fetch_data() 호출")
            raw_data = await self.fetch_data()
            self.logger.info(
                f"[{self.agent_id}] fetch_data() 완료 — "
                f"키 수: {len(raw_data) if isinstance(raw_data, dict) else '?'}"
            )
        except Exception:
            self.logger.error(
                f"[{self.agent_id}] fetch_data() 실패\n{traceback.format_exc()}"
            )
            return None

        # ── 2. 분석 ──
        try:
            self.logger.info(f"[{self.agent_id}] analyze() 호출")
            report = await self.analyze(raw_data)
            report.agent_id    = self.agent_id
            report.report_type = ReportType(report_type)
            report.period      = report.period or period_label(report_type)
            report.timestamp   = now_iso()

            errs = report.validate()
            if errs:
                self.logger.warning(
                    f"[{self.agent_id}] AgentReport 검증 경고: {errs}"
                )
        except Exception:
            self.logger.error(
                f"[{self.agent_id}] analyze() 실패\n{traceback.format_exc()}"
            )
            return None

        # ── 3. 저장 ──
        try:
            path = save_report_json(self.agent_id, report_type, report.to_dict())
            self.logger.info(f"[{self.agent_id}] 리포트 저장 완료 → {path}")
        except Exception:
            self.logger.error(
                f"[{self.agent_id}] 리포트 저장 실패\n{traceback.format_exc()}"
            )

        # ── 4. 텔레그램 전송 ──
        if send_telegram:
            await self._send_telegram(report)

        self._last_report = report
        self.logger.info(f"[{self.agent_id}] run() 완료 — {report}")
        return report

    async def _send_telegram(self, report: AgentReport) -> None:
        """텔레그램 발송 (공통 클라이언트 위임). 실패해도 파이프라인 중단 없음."""
        try:
            # 순환 임포트 방지를 위해 지연 임포트
            from shared.telegram_client import send_report as tg_send
            await tg_send(report)
            self.logger.info(f"[{self.agent_id}] 텔레그램 전송 완료")
        except Exception:
            self.logger.error(
                f"[{self.agent_id}] 텔레그램 전송 실패\n{traceback.format_exc()}"
            )

    # ──────────────────────────────────────────────
    # 편의 메서드
    # ──────────────────────────────────────────────

    def run_sync(
        self,
        report_type: str = "daily",
        send_telegram: bool = True,
    ) -> Optional[AgentReport]:
        """동기 컨텍스트에서 run() 을 호출하는 편의 메서드."""
        return asyncio.run(self.run(report_type, send_telegram))

    @property
    def last_report(self) -> Optional[AgentReport]:
        """마지막으로 생성된 AgentReport."""
        return self._last_report

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} agent_id={self.agent_id!r}>"
