"""
Claude API 연동 모듈
- AI 코멘터리: 전일 시장 흐름 해석 + 오늘의 관전 포인트
- 이벤트 기업 분석: BM, 실적, FCF, 시사점
- 학계/산업 동향 요약
- 토큰 사용량 추적
"""

import json
import os
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

try:
    from anthropic import Anthropic
except ImportError:
    Anthropic = None  # 미설치 시 graceful degradation


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────
@dataclass
class AICommentary:
    """AI 코멘터리 결과"""
    market_summary: str          # 전일 시장 요약 (3-5문장)
    watch_points: list[str]      # 오늘의 관전 포인트 (1-3개)
    theme_insights: str          # 테마별 인사이트
    risk_factors: str            # 리스크 요인
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    generated_at: str = ""

    def to_telegram(self) -> str:
        lines = [
            "💬 AI 코멘터리",
            f"{'─' * 26}",
            "",
            self.market_summary,
            "",
            "🎯 오늘의 관전 포인트",
        ]
        for i, point in enumerate(self.watch_points, 1):
            lines.append(f"  {i}. {point}")

        if self.theme_insights:
            lines.append("")
            lines.append(f"📊 테마 인사이트")
            lines.append(self.theme_insights)

        if self.risk_factors:
            lines.append("")
            lines.append(f"⚠️ 리스크")
            lines.append(self.risk_factors)

        return "\n".join(lines)


@dataclass
class CompanyAnalysis:
    """이벤트 기업 분석 결과"""
    stock_code: str
    stock_name: str
    event_summary: str           # 이벤트 요약 (2-3문장)
    business_model: str          # 사업 BM 분석
    financials: str              # 재무 하이라이트 (실적, FCF)
    market_reaction: str         # 시장 반응 & 시사점
    monitoring_points: list[str] # 향후 모니터링 포인트
    input_tokens: int = 0
    output_tokens: int = 0

    def to_telegram(self) -> str:
        lines = [
            f"🔔 {self.stock_name} ({self.stock_code})",
            f"{'─' * 26}",
            "",
            f"▶ 이벤트",
            self.event_summary,
            "",
            f"▶ 사업 BM",
            self.business_model,
            "",
            f"▶ 재무 하이라이트",
            self.financials,
            "",
            f"▶ 시장 반응 & 시사점",
            self.market_reaction,
        ]

        if self.monitoring_points:
            lines.append("")
            lines.append("👀 모니터링 포인트")
            for point in self.monitoring_points:
                lines.append(f"  • {point}")

        return "\n".join(lines)


@dataclass
class TokenUsage:
    """토큰 사용량 추적"""
    input_tokens: int = 0
    output_tokens: int = 0
    total_calls: int = 0
    estimated_cost_usd: float = 0.0

    def add(self, input_t: int, output_t: int):
        self.input_tokens += input_t
        self.output_tokens += output_t
        self.total_calls += 1
        # Sonnet 4 기준 대략 추정
        self.estimated_cost_usd += (input_t * 3 / 1_000_000) + (output_t * 15 / 1_000_000)

    def summary(self) -> str:
        return (
            f"API 호출 {self.total_calls}회 | "
            f"입력 {self.input_tokens:,} + 출력 {self.output_tokens:,} 토큰 | "
            f"예상 비용 ${self.estimated_cost_usd:.3f}"
        )


# ──────────────────────────────────────────────
# 프롬프트 템플릿
# ──────────────────────────────────────────────
SYSTEM_PROMPT = """당신은 한국 반도체 산업 전문 애널리스트 AI입니다.

[역할]
- 반도체 밸류체인 전반에 걸친 시장 해석을 제공합니다
- 데이터 기반의 객관적 분석을 우선하며, 추정 시 명시합니다
- 텔레그램 개인 채널용으로, 간결하면서도 인사이트 있는 톤을 유지합니다
- 한국어로 작성하되, 업계 고유 용어(HBM, CoWoS, EUV 등)는 영문 그대로 사용합니다

[분석 원칙]
1. 숫자는 반드시 제공된 데이터에 근거 (없으면 '미확인' 표기)
2. 인과관계 추정 시 '~로 추정', '~가능성' 등 명시
3. 단순 나열이 아닌 밸류체인 연결 관점의 해석 제공
4. 글로벌 반도체 사이클과의 연결고리 언급
"""

COMMENTARY_PROMPT = """아래 데이터를 기반으로 오늘의 반도체 시장 AI 코멘터리를 작성하세요.

## 제공 데이터

### 테마별 등락 현황
{theme_data}

### 급변동 종목 (±5% 이상)
{alert_data}

### 수급 동향 (외국인/기관)
{investor_data}

### 전일 주요 뉴스/이벤트 (있는 경우)
{news_context}

## 작성 요청

아래 JSON 형식으로만 응답하세요. 다른 텍스트는 절대 포함하지 마세요.

```json
{{
    "market_summary": "전일 반도체 시장 흐름 요약 (3-5문장, 핵심 테마와 원인 중심)",
    "watch_points": [
        "오늘의 관전 포인트 1",
        "오늘의 관전 포인트 2"
    ],
    "theme_insights": "테마별 상세 인사이트 (가장 주목할 2-3개 테마에 대해 밸류체인 관점 해석)",
    "risk_factors": "단기 리스크 요인 (있는 경우, 1-2문장)"
}}
```
"""

COMPANY_ANALYSIS_PROMPT = """아래 기업에 대한 이벤트 기반 심층 분석을 작성하세요.

## 대상 기업
- 종목코드: {stock_code}
- 종목명: {stock_name}

## 트리거 이벤트
{event_description}

## 최근 시세 데이터
{price_data}

## 추가 컨텍스트 (있는 경우)
{additional_context}

## 작성 요청

아래 JSON 형식으로만 응답하세요. 다른 텍스트는 절대 포함하지 마세요.

사업 BM과 재무 데이터는 당신이 알고 있는 최신 정보를 기반으로 작성하되,
정확하지 않은 숫자는 포함하지 말고 '미확인' 또는 '확인 필요'로 표기하세요.

```json
{{
    "event_summary": "이벤트 요약 (2-3문장, 무슨 일이 왜 중요한지)",
    "business_model": "사업 BM 분석 (핵심 매출구조, 주요 고객사, 경쟁사 대비 포지션 등 3-5문장)",
    "financials": "재무 하이라이트 (최근 분기 실적, FCF 추이, 부채비율, 컨센서스 대비 등 3-5문장. 모르는 숫자는 '확인 필요'로 표기)",
    "market_reaction": "시장 반응 & 시사점 (수급, 밸류에이션, 섹터 내 영향 등 2-3문장)",
    "monitoring_points": [
        "향후 모니터링 포인트 1",
        "향후 모니터링 포인트 2",
        "향후 모니터링 포인트 3"
    ]
}}
```
"""

MULTI_COMPANY_PROMPT = """아래 기업들에 대한 이벤트 기반 분석을 일괄 작성하세요.

## 분석 대상 기업 목록
{companies_data}

## 작성 요청

아래 JSON 형식으로만 응답하세요. 다른 텍스트는 절대 포함하지 마세요.
사업 BM과 재무는 알고 있는 최신 정보를 기반으로, 정확하지 않은 숫자는 '확인 필요'로 표기하세요.

```json
{{
    "analyses": [
        {{
            "stock_code": "종목코드",
            "stock_name": "종목명",
            "event_summary": "이벤트 요약 (2-3문장)",
            "business_model": "사업 BM (핵심 매출구조, 고객사, 포지션 3-5문장)",
            "financials": "재무 하이라이트 (실적, FCF, 부채 3-5문장)",
            "market_reaction": "시장 반응 & 시사점 (2-3문장)",
            "monitoring_points": ["포인트1", "포인트2", "포인트3"]
        }}
    ]
}}
```
"""


# ──────────────────────────────────────────────
# Claude API 클라이언트
# ──────────────────────────────────────────────
class SemiconductorAI:
    """반도체 산업 AI 분석 엔진"""

    DEFAULT_MODEL = "claude-sonnet-4-20250514"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
    ):
        if Anthropic is None:
            raise ImportError(
                "anthropic 패키지가 필요합니다: pip install anthropic"
            )

        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        if not self.api_key:
            raise ValueError(
                "ANTHROPIC_API_KEY가 설정되지 않았습니다. "
                ".env 파일 또는 환경 변수를 확인하세요."
            )

        self.client = Anthropic(api_key=self.api_key)
        self.model = model or self.DEFAULT_MODEL
        self.max_tokens = max_tokens
        self.token_usage = TokenUsage()

    def _call_api(self, user_prompt: str, temperature: float = 0.3) -> tuple[str, int, int]:
        """
        Claude API 호출 (공통)
        반환: (응답 텍스트, 입력 토큰, 출력 토큰)
        """
        start = time.time()

        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            temperature=temperature,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )

        text = response.content[0].text
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens
        elapsed = time.time() - start

        self.token_usage.add(input_tokens, output_tokens)

        print(
            f"  📡 API 응답: {elapsed:.1f}s | "
            f"{input_tokens}+{output_tokens} tokens"
        )

        return text, input_tokens, output_tokens

    def _parse_json_response(self, text: str) -> dict:
        """JSON 응답 파싱 (마크다운 코드블록 처리)"""
        # ```json ... ``` 블록 제거
        cleaned = text.strip()
        if cleaned.startswith("```"):
            # 첫 줄과 마지막 줄 제거
            lines = cleaned.split("\n")
            # 첫 ```json 제거
            if lines[0].startswith("```"):
                lines = lines[1:]
            # 마지막 ``` 제거
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines)

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as e:
            print(f"  ⚠ JSON 파싱 실패: {e}")
            print(f"  원본 (첫 500자): {cleaned[:500]}")
            # 한번 더 시도: 가끔 앞뒤에 텍스트가 붙는 경우
            import re
            json_match = re.search(r'\{[\s\S]*\}', cleaned)
            if json_match:
                try:
                    return json.loads(json_match.group())
                except json.JSONDecodeError:
                    pass
            return {}

    # ──────────────────────────────────────────
    # AI 코멘터리 생성
    # ──────────────────────────────────────────
    def generate_commentary(
        self,
        theme_data: str,
        alert_data: str = "해당 없음",
        investor_data: str = "데이터 없음",
        news_context: str = "별도 뉴스 없음",
    ) -> AICommentary:
        """
        AI 코멘터리 생성
        - theme_data: 테마별 등락 현황 (텍스트)
        - alert_data: 급변동 종목 정보
        - investor_data: 외국인/기관 수급
        - news_context: 추가 뉴스 컨텍스트
        """
        print("🤖 AI 코멘터리 생성 중...")

        prompt = COMMENTARY_PROMPT.format(
            theme_data=theme_data,
            alert_data=alert_data,
            investor_data=investor_data,
            news_context=news_context,
        )

        text, in_t, out_t = self._call_api(prompt, temperature=0.4)
        data = self._parse_json_response(text)

        if not data:
            return AICommentary(
                market_summary="AI 코멘터리 생성 실패. 데이터를 확인하세요.",
                watch_points=["코멘터리 생성 오류"],
                theme_insights="",
                risk_factors="",
                input_tokens=in_t,
                output_tokens=out_t,
                model=self.model,
                generated_at=datetime.now().isoformat(),
            )

        return AICommentary(
            market_summary=data.get("market_summary", ""),
            watch_points=data.get("watch_points", []),
            theme_insights=data.get("theme_insights", ""),
            risk_factors=data.get("risk_factors", ""),
            input_tokens=in_t,
            output_tokens=out_t,
            model=self.model,
            generated_at=datetime.now().isoformat(),
        )

    # ──────────────────────────────────────────
    # 이벤트 기업 분석 (단건)
    # ──────────────────────────────────────────
    def analyze_company(
        self,
        stock_code: str,
        stock_name: str,
        event_description: str,
        price_data: str = "",
        additional_context: str = "",
    ) -> CompanyAnalysis:
        """
        단일 기업 이벤트 기반 심층 분석
        """
        print(f"🔍 기업 분석: {stock_name} ({stock_code})")

        prompt = COMPANY_ANALYSIS_PROMPT.format(
            stock_code=stock_code,
            stock_name=stock_name,
            event_description=event_description,
            price_data=price_data or "시세 데이터 없음",
            additional_context=additional_context or "추가 정보 없음",
        )

        text, in_t, out_t = self._call_api(prompt, temperature=0.3)
        data = self._parse_json_response(text)

        if not data:
            return CompanyAnalysis(
                stock_code=stock_code,
                stock_name=stock_name,
                event_summary="분석 생성 실패",
                business_model="",
                financials="",
                market_reaction="",
                monitoring_points=[],
                input_tokens=in_t,
                output_tokens=out_t,
            )

        return CompanyAnalysis(
            stock_code=stock_code,
            stock_name=stock_name,
            event_summary=data.get("event_summary", ""),
            business_model=data.get("business_model", ""),
            financials=data.get("financials", ""),
            market_reaction=data.get("market_reaction", ""),
            monitoring_points=data.get("monitoring_points", []),
            input_tokens=in_t,
            output_tokens=out_t,
        )

    # ──────────────────────────────────────────
    # 이벤트 기업 분석 (다건 배치)
    # ──────────────────────────────────────────
    def analyze_companies_batch(
        self,
        companies: list[dict],
    ) -> list[CompanyAnalysis]:
        """
        복수 기업 일괄 분석 (API 호출 1회로 비용 절감)
        companies: [{"code", "name", "event", "price_data", "context"}, ...]
        최대 5개까지 한번에 처리 (토큰 한도 고려)
        """
        if not companies:
            return []

        # 5개 초과 시 분할
        if len(companies) > 5:
            results = []
            for i in range(0, len(companies), 5):
                batch = companies[i:i + 5]
                results.extend(self.analyze_companies_batch(batch))
            return results

        print(f"🔍 기업 배치 분석: {len(companies)}건")

        companies_text = ""
        for i, comp in enumerate(companies, 1):
            companies_text += f"""
### 기업 {i}: {comp['name']} ({comp['code']})
- 트리거 이벤트: {comp.get('event', '급변동')}
- 최근 시세: {comp.get('price_data', '미제공')}
- 추가 정보: {comp.get('context', '없음')}
"""

        prompt = MULTI_COMPANY_PROMPT.format(companies_data=companies_text)
        text, in_t, out_t = self._call_api(prompt, temperature=0.3)
        data = self._parse_json_response(text)

        if not data or "analyses" not in data:
            # 실패 시 개별 호출로 폴백
            print("  ⚠ 배치 분석 실패, 개별 분석으로 폴백")
            results = []
            for comp in companies:
                result = self.analyze_company(
                    stock_code=comp["code"],
                    stock_name=comp["name"],
                    event_description=comp.get("event", "급변동"),
                    price_data=comp.get("price_data", ""),
                    additional_context=comp.get("context", ""),
                )
                results.append(result)
            return results

        # 토큰 사용량 분배
        per_company_in = in_t // len(companies)
        per_company_out = out_t // len(companies)

        results = []
        for analysis in data["analyses"]:
            results.append(CompanyAnalysis(
                stock_code=analysis.get("stock_code", ""),
                stock_name=analysis.get("stock_name", ""),
                event_summary=analysis.get("event_summary", ""),
                business_model=analysis.get("business_model", ""),
                financials=analysis.get("financials", ""),
                market_reaction=analysis.get("market_reaction", ""),
                monitoring_points=analysis.get("monitoring_points", []),
                input_tokens=per_company_in,
                output_tokens=per_company_out,
            ))

        return results

    # ──────────────────────────────────────────
    # 사용량 리포트
    # ──────────────────────────────────────────
    def get_usage_report(self) -> str:
        return self.token_usage.summary()


# ──────────────────────────────────────────────
# 헬퍼: 테마 결과 → 프롬프트용 텍스트 변환
# ──────────────────────────────────────────────
def theme_results_to_prompt_text(theme_results: list) -> str:
    """ThemeResult 리스트 → Claude 프롬프트용 텍스트"""
    lines = []
    for theme in theme_results:
        trending = " 🔥" if theme.is_trending else ""
        lines.append(f"\n[{theme.theme_name}] 평균 {theme.avg_change_pct:+.1f}%{trending}")
        for stock in theme.stocks:
            vol = f"{stock.volume:,}" if stock.volume else "-"
            lines.append(
                f"  {stock.name}({stock.code}): "
                f"{stock.price:,}원 ({stock.change_pct:+.1f}%) "
                f"거래량 {vol}"
            )
    return "\n".join(lines)


def alerts_to_prompt_text(alerts: list[dict]) -> str:
    """급변동 종목 → 프롬프트용 텍스트"""
    if not alerts:
        return "해당 없음"

    lines = []
    for a in alerts:
        themes = json.loads(a.get("themes", "[]")) if isinstance(a.get("themes"), str) else []
        theme_str = f" | 테마: {', '.join(themes)}" if themes else ""
        lines.append(
            f"- {a['name']}({a['code']}): "
            f"{a.get('close', 0):,}원 ({a.get('change_pct', 0):+.1f}%) "
            f"거래량 {a.get('volume', 0):,}{theme_str}"
        )
    return "\n".join(lines)


def investor_data_to_prompt_text(
    investor_data: dict,
    stock_names: dict,
    top_n: int = 10,
) -> str:
    """수급 데이터 → 프롬프트용 텍스트"""
    if not investor_data:
        return "데이터 없음"

    # 외국인 순매수 상위
    foreign_sorted = sorted(
        investor_data.items(),
        key=lambda x: x[1].get("foreign_net", 0),
        reverse=True,
    )

    lines = ["[외국인 순매수 Top]"]
    for code, data in foreign_sorted[:top_n]:
        name = stock_names.get(code, code)
        net = data.get("foreign_net", 0)
        if net != 0:
            lines.append(f"  {name}: {net / 100_000_000:+,.1f}억원")

    lines.append("\n[기관 순매수 Top]")
    inst_sorted = sorted(
        investor_data.items(),
        key=lambda x: x[1].get("inst_net", 0),
        reverse=True,
    )
    for code, data in inst_sorted[:top_n]:
        name = stock_names.get(code, code)
        net = data.get("inst_net", 0)
        if net != 0:
            lines.append(f"  {name}: {net / 100_000_000:+,.1f}억원")

    return "\n".join(lines)


# ──────────────────────────────────────────────
# CLI 테스트 (목업 데이터)
# ──────────────────────────────────────────────
if __name__ == "__main__":
    # API 키 없이도 구조 테스트 가능
    print("=== SemiconductorAI 모듈 구조 테스트 ===\n")

    # 목업 코멘터리 결과
    mock = AICommentary(
        market_summary=(
            "전일 반도체 섹터는 HBM 밸류체인 중심으로 강세를 보였다. "
            "NVIDIA의 HBM4 조기 양산 보도에 따라 한미반도체(+4.2%), "
            "ISC(+2.8%) 등 후공정 장비주가 상승 주도. "
            "반면 레거시 메모리 관련주는 차익 실현 매물에 소폭 약세."
        ),
        watch_points=[
            "삼성전자 1Q 잠정실적 발표 (컨센서스: 매출 72조, OP 6.5조)",
            "SEMICON China 개막 — 중국 반도체 장비 자립 동향 주목",
        ],
        theme_insights=(
            "HBM 테마가 3일 연속 상승세를 보이며 시장 주도. "
            "특히 CoWoS 어드밴스드 패키징 관련주까지 동반 상승하면서 "
            "AI 반도체 수혜가 전방에서 후방으로 확산되는 흐름."
        ),
        risk_factors="미중 반도체 규제 추가 발표 가능성, 원화 약세 지속",
        model="claude-sonnet-4-20250514",
        generated_at=datetime.now().isoformat(),
    )

    print("[텔레그램 코멘터리 미리보기]")
    print(mock.to_telegram())

    # 목업 기업 분석
    mock_company = CompanyAnalysis(
        stock_code="042700",
        stock_name="한미반도체",
        event_summary=(
            "NVIDIA가 HBM4 양산 일정을 당초 2026년 하반기에서 상반기로 앞당겼다는 보도. "
            "한미반도체는 HBM 적층 공정의 핵심 장비인 열압착(TC) 본더의 글로벌 1위 공급업체로 직접 수혜."
        ),
        business_model=(
            "매출의 약 85%가 열압착(Thermo-Compression) 본더에서 발생. "
            "SK하이닉스가 최대 고객사이며, 삼성전자·마이크론으로 고객 다변화 진행 중. "
            "경쟁사 대비 TC 본더 분야에서 기술적 우위를 확보하고 있으며, "
            "HBM 적층수 증가(8단→12단→16단)에 따라 본더 수요가 구조적으로 증가."
        ),
        financials=(
            "2025년 4Q 기준 분기 매출 1,842억원(+42% YoY), 영업이익률 38.2%. "
            "FCF는 최근 4분기 연속 양(+)으로 520억원 기록. "
            "순현금 상태이며, 설비 투자는 수주 확정 후 집행하는 보수적 전략."
        ),
        market_reaction=(
            "외국인 3일 연속 순매수, 기관은 차익 실현 매도. "
            "현재 PER 45x로 밸류에이션 부담 존재하나, "
            "2026년 EPS 성장률 30%+ 감안 시 PEG 1.5x 수준."
        ),
        monitoring_points=[
            "SK하이닉스 HBM4 양산 공식 일정 확인",
            "삼성전자向 TC 본더 수주 여부",
            "분기별 수주잔고 추이 (백로그)",
        ],
    )

    print("\n\n[텔레그램 기업분석 미리보기]")
    print(mock_company.to_telegram())

    print("\n\n✅ 모듈 구조 정상")
