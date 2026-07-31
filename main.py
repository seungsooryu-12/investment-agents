"""
main.py — 멀티 에이전트 투자 분석 시스템 진입점

사용법:
    python main.py                          # 스케줄러 데몬 시작
    python main.py --run daily              # 모든 활성 에이전트 즉시 일간 실행
    python main.py --run weekly             # 주간 실행
    python main.py --agent semiconductor    # 특정 에이전트만 실행
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

# 프로젝트 루트를 sys.path 에 추가
sys.path.insert(0, str(Path(__file__).resolve().parent))

load_dotenv()

from shared.utils import get_logger

logger = get_logger("main")

# ──────────────────────────────────────────────
# 에이전트 레지스트리 (활성화 시 여기에 추가)
# ──────────────────────────────────────────────

def get_agent_registry() -> dict:
    """활성화된 에이전트 클래스 매핑을 반환한다."""
    registry: dict = {}

    try:
        from layer1_agents.semiconductor.agent import SemiconductorAgent
        registry["semiconductor"] = SemiconductorAgent
    except ImportError as e:
        logger.warning(f"semiconductor 에이전트 로드 실패: {e}")

    try:
        from layer1_agents.fx.agent import FXAgent
        registry["fx"] = FXAgent
    except ImportError as e:
        logger.warning(f"fx 에이전트 로드 실패: {e}")

    try:
        from layer1_agents.commodities.agent import CommoditiesAgent
        registry["commodities"] = CommoditiesAgent
    except ImportError as e:
        logger.warning(f"commodities 에이전트 로드 실패: {e}")

    try:
        from layer1_agents.quant.agent import QuantAgent
        registry["quant"] = QuantAgent
    except ImportError as e:
        logger.warning(f"quant 에이전트 로드 실패: {e}")

    try:
        from layer1_agents.krx.agent import KRXAgent
        registry["krx"] = KRXAgent
    except ImportError as e:
        logger.warning(f"krx 에이전트 로드 실패: {e}")

    try:
        from layer1_agents.macro.agent import MacroAgent
        registry["macro"] = MacroAgent
    except ImportError as e:
        logger.warning(f"macro 에이전트 로드 실패: {e}")

    try:
        from layer1_agents.us_market.agent import USMarketAgent
        registry["us_market"] = USMarketAgent
    except ImportError as e:
        logger.warning(f"us_market 에이전트 로드 실패: {e}")

    try:
        from layer1_agents.geopolitics.agent import GeopoliticsAgent
        registry["geopolitics"] = GeopoliticsAgent
    except ImportError as e:
        logger.warning(f"geopolitics 에이전트 로드 실패: {e}")

    return registry


# ──────────────────────────────────────────────
# 즉시 실행 모드
# ──────────────────────────────────────────────

async def run_agents(
    report_type: str,
    target_agent: str = "all",
    send_telegram: bool = True,
) -> None:
    """지정한 에이전트들을 병렬로 실행한다."""
    registry = get_agent_registry()

    if target_agent != "all":
        if target_agent not in registry:
            logger.error(f"알 수 없는 에이전트: {target_agent}")
            return
        agents_to_run = {target_agent: registry[target_agent]}
    else:
        agents_to_run = registry

    if not agents_to_run:
        logger.warning("실행할 에이전트가 없습니다.")
        return

    logger.info(
        f"에이전트 실행 시작 — type={report_type}, "
        f"agents={list(agents_to_run.keys())}"
    )

    # 인스턴스 생성
    instances = {name: cls() for name, cls in agents_to_run.items()}

    # 병렬 실행
    results = await asyncio.gather(
        *[
            agent.run(report_type=report_type, send_telegram=send_telegram)
            for agent in instances.values()
        ],
        return_exceptions=True,
    )

    # 결과 요약
    for name, result in zip(instances.keys(), results):
        if isinstance(result, Exception):
            logger.error(f"[{name}] 실행 오류: {result}")
        elif result is None:
            logger.warning(f"[{name}] 결과 없음 (실패)")
        else:
            logger.info(f"[{name}] ✅ 완료 — {result}")


# ──────────────────────────────────────────────
# 스케줄러 모드
# ──────────────────────────────────────────────

async def start_scheduler() -> None:
    """APScheduler 기반 스케줄러를 시작한다."""
    try:
        from scheduler.runner import start as scheduler_start
        await scheduler_start()
    except ImportError:
        logger.warning("scheduler/runner.py 미구현 — 스케줄러 대신 한 번 실행합니다.")
        await run_agents("daily")


# ──────────────────────────────────────────────
# CLI 진입점
# ──────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="멀티 에이전트 투자 분석 시스템",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--run",
        choices=["daily", "weekly", "monthly"],
        help="즉시 실행할 리포트 타입 (기본: 스케줄러 데몬 시작)",
    )
    parser.add_argument(
        "--agent",
        default="all",
        help="실행할 에이전트 ID (기본: all)",
    )
    parser.add_argument(
        "--no-telegram",
        action="store_true",
        help="텔레그램 전송 건너뜀",
    )
    args = parser.parse_args()

    if args.run:
        asyncio.run(
            run_agents(
                report_type=args.run,
                target_agent=args.agent,
                send_telegram=not args.no_telegram,
            )
        )
    else:
        asyncio.run(start_scheduler())


if __name__ == "__main__":
    main()
