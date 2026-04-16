"""
run_daily.py — 활성화된 에이전트 일간 리포트 실행 & 텔레그램 전송

실행:
    python run_daily.py                     # 모든 에이전트 병렬 실행 + 텔레그램 전송
    python run_daily.py --no-tg             # 리포트 생성만 (텔레그램 전송 X)
    python run_daily.py --agent us_market   # us_market 에이전트만
    python run_daily.py --agent fx          # fx 에이전트만
    python run_daily.py --agent commodities # 원자재만
    python run_daily.py --type weekly       # 주간 리포트 (기본: daily)
"""

import sys
import asyncio
import argparse
from pathlib import Path

# ── 프로젝트 루트를 PYTHONPATH에 추가 ─────────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

# ── .env 로드 ─────────────────────────────────────────────────
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

# ── 에이전트 임포트 ───────────────────────────────────────────
from layer1_agents.commodities.agent import CommoditiesAgent
from layer1_agents.fx.agent import FXAgent
from layer1_agents.us_market.agent import USMarketAgent


AGENTS = {
    "us_market":   USMarketAgent,
    "commodities": CommoditiesAgent,
    "fx":          FXAgent,
}

AGENT_LABELS = {
    "us_market":   "🇺🇸 미국시장",
    "commodities": "🛢️  원자재",
    "fx":          "💱 환율",
}


async def run_one(name: str, cls, send_telegram: bool) -> tuple[str, object]:
    """단일 에이전트 실행 후 (이름, 결과) 반환."""
    label = AGENT_LABELS.get(name, name)
    print(f"\n{'─'*50}")
    print(f"  {label} 에이전트 시작")
    print(f"{'─'*50}")
    agent = cls()
    result = await agent.run(report_type="daily", send_telegram=send_telegram)
    return name, result


async def main(target: str = "all", report_type: str = "daily", send_telegram: bool = True):
    print("=" * 60)
    print(f"  멀티 에이전트 — {report_type.upper()} 리포트 실행")
    print(f"  대상: {target.upper()}  |  텔레그램: {'ON' if send_telegram else 'OFF'}")
    print("=" * 60)

    # 실행 대상 선택
    if target == "all":
        to_run = AGENTS
    elif target in AGENTS:
        to_run = {target: AGENTS[target]}
    else:
        print(f"❌ 알 수 없는 에이전트: {target}  (선택 가능: {', '.join(AGENTS)})")
        return

    # 병렬 실행
    tasks = [run_one(name, cls, send_telegram) for name, cls in to_run.items()]
    # run_one에서 report_type 전달하도록 내부 함수 참조 재정의
    async def run_one_typed(name, cls, send_telegram):
        label = AGENT_LABELS.get(name, name)
        print(f"\n{'─'*50}\n  {label} 에이전트 시작\n{'─'*50}")
        agent = cls()
        result = await agent.run(report_type=report_type, send_telegram=send_telegram)
        return name, result
    tasks = [run_one_typed(name, cls, send_telegram) for name, cls in to_run.items()]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # 결과 요약
    print("\n" + "=" * 60)
    print("  [ 실행 결과 요약 ]")
    print("=" * 60)
    for item in results:
        if isinstance(item, Exception):
            print(f"  ❌ 오류: {item}")
            continue
        name, report = item
        label = AGENT_LABELS.get(name, name)
        if report is None:
            print(f"  ❌ {label}: 실패")
        else:
            print(f"  ✅ {label}")
            print(f"     심리: {report.sentiment.value.upper()}  "
                  f"신뢰도: {report.confidence:.0%}")
            if report.summary:
                print(f"     요약: {report.summary[0]}")

    if send_telegram:
        print("\n📨 텔레그램 전송 완료 — 텔레그램을 확인하세요!")
    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--agent", default="all",
        choices=["all"] + list(AGENTS.keys()),
        help="실행할 에이전트 (기본: all)",
    )
    parser.add_argument(
        "--type", default="daily",
        choices=["daily", "weekly", "monthly"],
        help="리포트 종류 (기본: daily)",
    )
    parser.add_argument("--no-tg", action="store_true", help="텔레그램 전송 안 함")
    args = parser.parse_args()

    asyncio.run(main(target=args.agent, report_type=args.type, send_telegram=not args.no_tg))
