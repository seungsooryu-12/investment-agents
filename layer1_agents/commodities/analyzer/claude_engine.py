"""
Claude API 호출 + 응답 파싱 엔진
원자재 에이전트 전용 Claude 분석 레이어
"""

import json
import logging
from typing import Any, Optional

from shared.claude_client import ClaudeClient

logger = logging.getLogger("agent.commodities.claude_engine")


class CommoditiesClaudeEngine:
    """원자재 분석용 Claude API 엔진"""

    def __init__(self, client: Optional[ClaudeClient] = None):
        self.client = client or ClaudeClient()

    async def analyze_daily(
        self,
        market_data: str,
        technical_data: str,
        prompt_template: str,
        system_prompt: str,
    ) -> Optional[dict[str, Any]]:
        """일간 시황 분석 (프롬프트 #1)"""

        prompt = prompt_template.format(
            market_data=market_data,
            technical_data=technical_data,
        )

        return await self._call_claude(prompt, system_prompt, "일간 시황")

    async def analyze_event(
        self,
        event_type: str,
        event_data: str,
        consensus: str,
        prompt_template: str,
        system_prompt: str,
    ) -> Optional[dict[str, Any]]:
        """이벤트 심층 분석 (프롬프트 #2)"""

        prompt = prompt_template.format(
            event_type=event_type,
            event_data=event_data,
            consensus=consensus,
        )

        return await self._call_claude(prompt, system_prompt, f"이벤트 심층({event_type})")

    async def generate_telegram(
        self,
        analysis_json: str,
        prompt_template: str,
        system_prompt: Optional[str] = None,
    ) -> Optional[str]:
        """텔레그램 요약 메시지 생성 (프롬프트 #3)"""

        prompt = prompt_template.format(analysis_json=analysis_json)

        try:
            response = await self.client.complete(
                prompt=prompt,
                system=system_prompt or "당신은 원자재 시장 애널리스트입니다. 텔레그램 메시지 형식으로 요약하세요.",
                max_tokens=2000,
                temperature=0.3,
            )
            return response
        except Exception as e:
            logger.error(f"텔레그램 요약 생성 실패: {e}")
            return None

    async def analyze_weekly(
        self,
        market_data: str,
        technical_data: str,
        prompt_template: str,
        system_prompt: str,
    ) -> Optional[dict[str, Any]]:
        """주간 종합 분석"""

        prompt = prompt_template.format(
            market_data=market_data,
            technical_data=technical_data,
        )

        return await self._call_claude(prompt, system_prompt, "주간 종합")

    async def analyze_monthly(
        self,
        market_data: str,
        technical_data: str,
        prompt_template: str,
        system_prompt: str,
    ) -> Optional[dict[str, Any]]:
        """월간 전략 분석"""

        prompt = prompt_template.format(
            market_data=market_data,
            technical_data=technical_data,
        )

        return await self._call_claude(prompt, system_prompt, "월간 전략")

    async def _call_claude(
        self,
        prompt: str,
        system: str,
        label: str,
    ) -> Optional[dict[str, Any]]:
        """Claude API 호출 + JSON 파싱 공통 로직"""

        logger.info(f"Claude {label} 분석 호출 (프롬프트 길이: {len(prompt)}자)")

        try:
            result = await self.client.complete_json(
                prompt=prompt,
                system=system,
                max_tokens=8192,
            )

            if result:
                logger.info(f"Claude {label} 분석 완료: {list(result.keys())}")
            else:
                logger.warning(f"Claude {label} 분석 결과 비어있음")

            return result

        except json.JSONDecodeError as e:
            logger.error(f"Claude {label} JSON 파싱 실패: {e}")
            return None
        except Exception as e:
            logger.error(f"Claude {label} 분석 예외: {e}")
            return None


def build_market_data_summary(raw_data: dict[str, Any]) -> str:
    """원시 데이터를 Claude 프롬프트용 텍스트로 압축 요약"""

    sections = []

    # 선물 가격 요약
    futures = raw_data.get("yfinance", {}).get("futures", {})
    if futures:
        lines = ["## 선물 가격"]
        for ticker, data in futures.items():
            if not isinstance(data, dict):
                continue
            closes = data.get("close", [])
            if not closes:
                continue

            latest = closes[-1]
            prev = closes[-2] if len(closes) >= 2 else latest
            chg = ((latest - prev) / prev * 100) if prev != 0 else 0

            lines.append(f"- {ticker}: ${latest:.2f} ({chg:+.2f}%)")
        sections.append("\n".join(lines))

    # ETF 요약
    etfs = raw_data.get("yfinance", {}).get("etfs", {})
    if etfs:
        lines = ["## ETF"]
        for ticker, data in etfs.items():
            if not isinstance(data, dict):
                continue
            closes = data.get("close", [])
            if not closes:
                continue
            latest = closes[-1]
            prev = closes[-2] if len(closes) >= 2 else latest
            chg = ((latest - prev) / prev * 100) if prev != 0 else 0
            lines.append(f"- {ticker}: ${latest:.2f} ({chg:+.2f}%)")
        sections.append("\n".join(lines))

    # EIA 데이터 요약
    eia = raw_data.get("eia", {})
    if eia:
        lines = ["## EIA 데이터"]
        crude_inv = eia.get("crude_inventory")
        if crude_inv and isinstance(crude_inv, list) and len(crude_inv) > 0:
            latest_inv = crude_inv[0]
            val = latest_inv.get("value")
            period = latest_inv.get("period")
            lines.append(f"- 원유재고 ({period}): {val} {latest_inv.get('units', 'MBBL')}")

        crude_chg = eia.get("crude_change")
        if crude_chg and isinstance(crude_chg, list) and len(crude_chg) > 0:
            latest_chg = crude_chg[0]
            val = latest_chg.get("value")
            lines.append(f"- 원유재고 주간변동: {val:+.1f}" if val else "- 원유재고 주간변동: N/A")

        nat_gas = eia.get("nat_gas_storage")
        if nat_gas and isinstance(nat_gas, list) and len(nat_gas) > 0:
            latest_gas = nat_gas[0]
            val = latest_gas.get("value")
            lines.append(f"- 천연가스 저장량: {val}")

        sections.append("\n".join(lines))

    # USDA WASDE 요약
    usda = raw_data.get("usda", {})
    usda_data = usda.get("data", {})
    if usda_data:
        lines = ["## USDA WASDE"]
        if usda.get("is_release_day"):
            lines.append("** WASDE 발표일 **")
        for crop in ["Corn", "Wheat", "Soybeans"]:
            crop_data = usda_data.get(crop, {})
            if crop_data:
                lines.append(f"- {crop}: {json.dumps(crop_data, ensure_ascii=False)[:200]}")
        sections.append("\n".join(lines))

    # 전략광물 요약
    strategic = raw_data.get("strategic_minerals", {})
    if strategic:
        lines = ["## 전략광물"]
        for mineral in ["lithium", "tungsten", "rare_earth"]:
            mineral_data = strategic.get(mineral, {})
            if isinstance(mineral_data, dict):
                source = mineral_data.get("source", "none")
                lines.append(f"- {mineral}: source={source}")

                # ETF proxy 데이터
                etf_proxy = mineral_data.get("etf_proxy")
                if etf_proxy and isinstance(etf_proxy, dict):
                    lines.append(f"  ETF proxy: {etf_proxy.get('ticker')} = {etf_proxy.get('latest')} ({etf_proxy.get('change_pct', 'N/A')}%)")

        sections.append("\n".join(lines))

    # 뉴스 요약
    news = raw_data.get("news", {})
    if news:
        lines = ["## 뉴스 헤드라인"]
        yf_news = news.get("yfinance_news", [])
        for item in yf_news[:10]:
            lines.append(f"- [{item.get('ticker', '')}] {item.get('title', '')}")

        triggers = news.get("keyword_triggers", {})
        if triggers:
            lines.append(f"\n⚠️ 키워드 트리거 감지: {list(triggers.keys())}")

        sections.append("\n".join(lines))

    # FX 참조
    fx = raw_data.get("yfinance", {}).get("fx", {})
    if fx:
        lines = ["## FX 참조"]
        for ticker, data in fx.items():
            if not isinstance(data, dict):
                continue
            closes = data.get("close", [])
            if closes:
                lines.append(f"- {ticker}: {closes[-1]:.2f}")
        sections.append("\n".join(lines))

    return "\n\n".join(sections) if sections else "데이터 없음"
