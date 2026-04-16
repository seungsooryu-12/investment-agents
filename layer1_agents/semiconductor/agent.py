"""
layer1_agents/semiconductor/agent.py
반도체 섹터 분석 에이전트.

BaseAgent 를 상속하고 fetch_data() + analyze() 만 구현한다.
"""

from __future__ import annotations

import json
import traceback
from typing import Any

from dotenv import load_dotenv

from shared.base_agent import BaseAgent
from shared.claude_client import ClaudeClient
from shared.schema import (
    AgentReport,
    InvestmentIdea,
    KeySignal,
    MarketOutlook,
    ReportType,
    Sentiment,
)
from shared.utils import get_logger, now_iso, period_label, today_str

from layer1_agents.semiconductor.fetcher import fetch_all
from layer1_agents.semiconductor.prompts import (
    DAILY_ANALYSIS_PROMPT,
    MONTHLY_ANALYSIS_PROMPT,
    SYSTEM_PROMPT,
    WEEKLY_ANALYSIS_PROMPT,
)

load_dotenv()

logger = get_logger("agent.semiconductor")


class SemiconductorAgent(BaseAgent):
    """
    반도체 섹터 분석 에이전트.

    수집: 미국/한국 반도체 주가, FRED 거시, 환율, KRX 수급
    분석: Claude API 로 일간/주간/월간 투자 리포트 생성
    """

    AGENT_ID = "semiconductor"

    def __init__(self) -> None:
        super().__init__()
        self._claude = ClaudeClient()
        logger.info("SemiconductorAgent 초기화 완료")

    # ──────────────────────────────────────────────
    # fetch_data (BaseAgent 추상 메서드 구현)
    # ──────────────────────────────────────────────

    async def fetch_data(self) -> dict:
        """
        반도체 섹터 데이터 수집.
        실행 시점의 report_type 은 run() 에서 전달받지 않으므로
        기본 daily 기준으로 수집하고, analyze() 에서 report_type 을 참고한다.
        """
        return await fetch_all(report_type="daily")

    # ──────────────────────────────────────────────
    # analyze (BaseAgent 추상 메서드 구현)
    # ──────────────────────────────────────────────

    async def analyze(self, raw_data: dict) -> AgentReport:
        """
        수집된 raw_data 를 Claude 로 분석하여 AgentReport 반환.
        """
        report_type_str = raw_data.get("meta", {}).get("report_type", "daily")
        date_str        = raw_data.get("meta", {}).get("fetch_date", today_str())

        logger.info(f"[semiconductor] 분석 시작 — type={report_type_str}, date={date_str}")

        # ── 프롬프트 선택 ──
        prompt_template = {
            "daily":   DAILY_ANALYSIS_PROMPT,
            "weekly":  WEEKLY_ANALYSIS_PROMPT,
            "monthly": MONTHLY_ANALYSIS_PROMPT,
        }.get(report_type_str, DAILY_ANALYSIS_PROMPT)

        prompt = prompt_template.format(
            date=date_str,
            week=period_label("weekly"),
            month=period_label("monthly"),
            raw_data=self._summarize_raw_data(raw_data),
        )

        # ── Claude API 호출 ──
        try:
            result_dict = await self._claude.complete_json(
                prompt=prompt,
                system=SYSTEM_PROMPT,
                max_tokens=8192,
            )
        except Exception:
            logger.error(f"[semiconductor] Claude 분석 실패\n{traceback.format_exc()}")
            return self._fallback_report(report_type_str, date_str, raw_data)

        # ── AgentReport 조립 ──
        report = self._build_report(result_dict, report_type_str, date_str, raw_data)
        logger.info(f"[semiconductor] 분석 완료 — {report}")
        return report

    # ──────────────────────────────────────────────
    # run() 오버라이드 — report_type 을 fetch 에 전달
    # ──────────────────────────────────────────────

    async def run(
        self,
        report_type: str = "daily",
        send_telegram: bool = True,
    ):
        """
        BaseAgent.run() 을 오버라이드하여
        report_type 을 fetch_data 단계에 전달한다.
        """
        logger.info(f"[semiconductor] run() 시작 — report_type={report_type}")

        # fetch_data 에 report_type 전달 (fetcher.fetch_all 이 period 조정)
        try:
            raw_data = await fetch_all(report_type=report_type)
        except Exception:
            logger.error(
                f"[semiconductor] fetch_all() 실패\n{traceback.format_exc()}"
            )
            return None

        # raw_data 에 report_type 메타 삽입
        raw_data.setdefault("meta", {})["report_type"] = report_type

        # analyze
        try:
            report = await self.analyze(raw_data)
            report.agent_id    = self.AGENT_ID
            report.report_type = ReportType(report_type)
            report.period      = report.period or period_label(report_type)
            report.timestamp   = now_iso()
        except Exception:
            logger.error(
                f"[semiconductor] analyze() 실패\n{traceback.format_exc()}"
            )
            return None

        # 저장
        from shared.utils import save_report_json
        try:
            path = save_report_json(self.AGENT_ID, report_type, report.to_dict())
            logger.info(f"[semiconductor] 리포트 저장 → {path}")
        except Exception:
            logger.error(
                f"[semiconductor] 저장 실패\n{traceback.format_exc()}"
            )

        # HTML 리포트 저장
        html_path = None
        if report_type == "daily":
            try:
                html_path = _save_html_report(report, raw_data)
                if html_path:
                    logger.info(f"[semiconductor] HTML 저장 → {html_path}")
            except Exception:
                logger.warning(
                    f"[semiconductor] HTML 저장 실패\n{traceback.format_exc()}"
                )

        # 텔레그램
        if send_telegram:
            await self._send_telegram(report)
            # HTML 파일 첨부 전송
            if html_path and html_path.exists():
                try:
                    from shared.telegram_client import send_document as tg_doc
                    caption = f"🔬 반도체 리포트 {today_str()} — 상세 HTML"
                    await tg_doc(str(html_path), caption=caption)
                    logger.info("[semiconductor] 텔레그램 HTML 첨부 전송 완료")
                except Exception:
                    logger.warning(
                        f"[semiconductor] 텔레그램 HTML 첨부 실패\n{traceback.format_exc()}"
                    )

        self._last_report = report
        return report

    # ──────────────────────────────────────────────
    # 내부 헬퍼
    # ──────────────────────────────────────────────

    def _summarize_raw_data(self, raw_data: dict) -> str:
        """
        원시 데이터를 Claude 에 전달하기 위해 핵심 내용만 추출·압축한다.
        전체 데이터를 그대로 전달하면 토큰 낭비가 발생하므로 요약한다.
        (기존 필드 + 신규 KRX/글로벌/학계/리서치 필드 통합)
        """
        summary: dict[str, Any] = {}

        # ── [기존] 미국 주가 최신값 추출 ──
        stocks = raw_data.get("stocks", {})
        stock_summary: dict[str, Any] = {}
        for ticker, data in stocks.items():
            if data and data.get("close"):
                closes = data["close"]
                dates  = data.get("dates", [])
                info   = data.get("info", {})
                stock_summary[ticker] = {
                    "latest_close": closes[-1] if closes else None,
                    "prev_close":   closes[-2] if len(closes) >= 2 else None,
                    "change_pct":   self._calc_change_pct(closes),
                    "5d_return":    self._calc_return(closes, n=5),
                    "name":         info.get("name", ticker),
                    "market_cap":   info.get("market_cap"),
                    "pe_ratio":     info.get("pe_ratio"),
                    "52w_high":     info.get("52w_high"),
                    "52w_low":      info.get("52w_low"),
                    "latest_date":  dates[-1] if dates else None,
                }
        summary["stocks"] = stock_summary

        # ── [기존] 환율 ──
        fx = raw_data.get("fx", {})
        fx_summary: dict[str, Any] = {}
        for pair, data in fx.items():
            if data and data.get("close"):
                closes = data["close"]
                fx_summary[pair] = {
                    "latest": closes[-1] if closes else None,
                    "change_pct": self._calc_change_pct(closes),
                }
        summary["fx"] = fx_summary

        # ── [기존] FRED 거시 지표 ──
        macro = raw_data.get("macro", {})
        macro_summary: dict[str, Any] = {}
        for key, obs_list in macro.items():
            if obs_list and isinstance(obs_list, list):
                latest = obs_list[0]
                macro_summary[key] = {
                    "date":  latest.get("date"),
                    "value": latest.get("value"),
                }
        summary["macro"] = macro_summary

        # ── [신규] 국내 KRX 테마 — 상위/하위 5개 + 트렌딩 ──
        kr_themes = raw_data.get("kr_themes", [])
        if kr_themes:
            sorted_themes = sorted(kr_themes, key=lambda t: t.get("avg_change_pct", 0), reverse=True)
            trending = [t for t in kr_themes if t.get("is_trending")]
            summary["kr_themes"] = {
                "top5":     [
                    {
                        "theme": t["theme_name"],
                        "avg_change_pct": t["avg_change_pct"],
                        "top_gainer": t.get("top_gainer"),
                        "is_trending": t.get("is_trending"),
                    }
                    for t in sorted_themes[:5]
                ],
                "bottom5":  [
                    {
                        "theme": t["theme_name"],
                        "avg_change_pct": t["avg_change_pct"],
                        "top_loser": t.get("top_loser"),
                    }
                    for t in sorted_themes[-5:]
                ],
                "trending_themes": [t["theme_name"] for t in trending],
                "total_themes": len(kr_themes),
            }

        # ── [신규] 수급 — 순매수 상위 5종목 ──
        investor_flows = raw_data.get("investor_flows", {})
        if investor_flows:
            sorted_flows = sorted(
                [
                    {"code": code, **data}
                    for code, data in investor_flows.items()
                    if isinstance(data, dict)
                ],
                key=lambda x: (x.get("foreign_net") or 0) + (x.get("inst_net") or 0),
                reverse=True,
            )
            summary["top_investor_flows"] = sorted_flows[:5]

        # ── [신규] 글로벌 벤치마크 ──
        global_bm = raw_data.get("global_benchmark", {})
        if global_bm:
            summary["global_benchmark"] = {
                "sox": global_bm.get("sox"),
                "global_semis": global_bm.get("global_semis", [])[:8],
                "macro": global_bm.get("macro", []),
                "kr_adrs": global_bm.get("kr_adrs", []),
            }

        # ── [신규] 학계 동향 — 상위 3논문 ──
        academic = raw_data.get("academic_trends", {})
        if academic and academic.get("papers"):
            summary["academic_trends"] = {
                "top_papers": academic["papers"][:3],
                "top_keywords": academic.get("top_keywords", [])[:8],
                "total_count": academic.get("total_count", 0),
            }

        # ── [신규] 증권사 리서치 ──
        research = raw_data.get("research_reports", {})
        if research and research.get("reports"):
            summary["research_reports"] = {
                "recent_reports": research["reports"][:5],
                "target_changes": research.get("target_changes", []),
                "total_count": research.get("total_count", 0),
            }

        summary["fetch_date"]  = raw_data.get("meta", {}).get("fetch_date", today_str())
        summary["report_type"] = raw_data.get("meta", {}).get("report_type", "daily")
        summary["trading_day"] = raw_data.get("meta", {}).get("trading_day")

        return json.dumps(summary, ensure_ascii=False, indent=2)

    @staticmethod
    def _calc_change_pct(closes: list) -> str:
        """전일 대비 변동률 문자열 반환. e.g. '+2.34%'"""
        try:
            if len(closes) < 2 or closes[-2] == 0:
                return "N/A"
            pct = (closes[-1] - closes[-2]) / closes[-2] * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.2f}%"
        except Exception:
            return "N/A"

    @staticmethod
    def _calc_return(closes: list, n: int = 5) -> str:
        """최근 n일 누적 수익률 문자열 반환."""
        try:
            if len(closes) < 2 or closes[-min(n, len(closes))] == 0:
                return "N/A"
            start = closes[-min(n, len(closes))]
            pct   = (closes[-1] - start) / start * 100
            sign  = "+" if pct >= 0 else ""
            return f"{sign}{pct:.2f}%"
        except Exception:
            return "N/A"

    def _build_report(
        self,
        result: dict,
        report_type_str: str,
        date_str: str,
        raw_data: dict,
    ) -> AgentReport:
        """Claude 응답 dict → AgentReport 변환."""

        # KeySignal 리스트
        key_signals = [
            KeySignal(
                name=s.get("name", ""),
                value=s.get("value", ""),
                unit=s.get("unit", ""),
                change=s.get("change", ""),
                significance=s.get("significance", "medium"),
                description=s.get("description", ""),
            )
            for s in result.get("key_signals", [])
        ]

        # InvestmentIdea 리스트
        investment_ideas = [
            InvestmentIdea(
                ticker=i.get("ticker", ""),
                name=i.get("name", ""),
                direction=i.get("direction", "neutral"),
                rationale=i.get("rationale", ""),
                time_horizon=i.get("time_horizon", "1M"),
                target_price=i.get("target_price"),
                stop_loss=i.get("stop_loss"),
            )
            for i in result.get("investment_ideas", [])
        ]

        # MarketOutlook
        outlook_raw = result.get("market_outlook", {})
        market_outlook = MarketOutlook(
            base=outlook_raw.get("base", ""),
            bull=outlook_raw.get("bull", ""),
            bear=outlook_raw.get("bear", ""),
        )

        # raw_data_refs 자동 생성
        raw_data_refs = (
            [f"yfinance:{t}" for t in raw_data.get("meta", {}).get("tickers", {}).get("us", [])]
            + [f"yfinance:{t}" for t in raw_data.get("meta", {}).get("tickers", {}).get("kr", [])]
            + [f"FRED:{s}" for s in ["PCE", "PPIACO", "INDPRO", "DGS10", "T10Y2Y"]]
        )

        return AgentReport(
            agent_id=self.AGENT_ID,
            report_type=ReportType(report_type_str),
            timestamp=now_iso(),
            period=period_label(report_type_str),
            summary=result.get("summary", [])[:3],
            sentiment=Sentiment(result.get("sentiment", "neutral")),
            confidence=float(result.get("confidence", 0.5)),
            key_signals=key_signals,
            market_outlook=market_outlook,
            investment_ideas=investment_ideas,
            risks=result.get("risks", []),
            telegram_summary=result.get("telegram_summary", ""),
            raw_data_refs=raw_data_refs,
            raw_data={},   # 저장 용량 절약 — 필요 시 raw_data 전달 가능
        )

    def _fallback_report(
        self,
        report_type_str: str,
        date_str: str,
        raw_data: dict,
    ) -> AgentReport:
        """Claude 실패 시 최소 정보로 구성된 폴백 리포트."""
        return AgentReport(
            agent_id=self.AGENT_ID,
            report_type=ReportType(report_type_str),
            timestamp=now_iso(),
            period=period_label(report_type_str),
            summary=["Claude API 분석 실패 — 데이터 수집은 완료됨", "수동 확인 필요"],
            sentiment=Sentiment.NEUTRAL,
            confidence=0.0,
            telegram_summary="⚠️ [반도체] Claude 분석 실패. 수동 확인 바람.",
        )


# ──────────────────────────────────────────────
# HTML 리포트 생성 헬퍼
# ──────────────────────────────────────────────

def _save_html_report(report: "AgentReport", raw_data: dict):
    """AgentReport → HTML 파일로 저장하고 Path를 반환한다."""
    from pathlib import Path as _Path
    from shared.utils import today_str as _today_str

    today = _today_str()
    html_dir = _Path("outputs") / "daily" / today
    html_dir.mkdir(parents=True, exist_ok=True)
    html_path = html_dir / "semiconductor_report.html"

    html = _build_semiconductor_html(report, raw_data, today)
    html_path.write_text(html, encoding="utf-8")
    return html_path


def _build_semiconductor_html(report: "AgentReport", raw_data: dict, today: str) -> str:
    """AgentReport를 보기 좋은 HTML 문자열로 변환한다."""
    SENT_COLOR = {
        "bullish": "#22c55e", "bearish": "#ef4444",
        "neutral": "#94a3b8", "mixed": "#f59e0b",
    }
    sent_val = report.sentiment.value if hasattr(report.sentiment, "value") else str(report.sentiment)
    color = SENT_COLOR.get(sent_val, "#94a3b8")
    conf_pct = int(report.confidence * 100)

    # 요약 bullet
    summary_html = "".join(f"<li>{s}</li>" for s in (report.summary or []))

    # 핵심 시그널 테이블
    signals_rows = ""
    for sig in (report.key_signals or []):
        name = getattr(sig, "name", "")
        val  = getattr(sig, "value", "") or ""
        sig_level = getattr(sig, "significance", "")
        desc = getattr(sig, "description", "") or ""
        sig_badge_color = {"high": "#ef4444", "medium": "#f59e0b", "low": "#94a3b8"}.get(sig_level, "#94a3b8")
        signals_rows += (
            f"<tr><td>{name}</td><td>{val}</td>"
            f"<td><span style='color:{sig_badge_color};font-weight:600'>{sig_level}</span></td>"
            f"<td style='font-size:0.85em'>{desc}</td></tr>"
        )

    # 투자 아이디어
    ideas_rows = ""
    for idea in (report.investment_ideas or []):
        ticker    = getattr(idea, "ticker", "") or ""
        direction = getattr(idea, "direction", "") or ""
        rationale = getattr(idea, "rationale", "") or ""
        horizon   = getattr(idea, "time_horizon", "") or ""
        dir_color = "#22c55e" if "long" in direction.lower() or "buy" in direction.lower() else \
                    "#ef4444" if "short" in direction.lower() or "sell" in direction.lower() else "#94a3b8"
        ideas_rows += (
            f"<tr><td><b>{ticker}</b></td>"
            f"<td style='color:{dir_color};font-weight:600'>{direction}</td>"
            f"<td>{horizon}</td><td style='font-size:0.85em'>{rationale}</td></tr>"
        )

    # 전망 시나리오
    outlook = report.market_outlook
    base_txt = getattr(outlook, "base", "") if outlook else ""
    bull_txt = getattr(outlook, "bull", "") if outlook else ""
    bear_txt = getattr(outlook, "bear", "") if outlook else ""

    # 리스크
    risks_html = "".join(f"<li>{r}</li>" for r in (report.risks or []))

    # 미국 반도체 주가 스냅샷
    us_prices = raw_data.get("us_stocks", {})
    price_rows = ""
    for ticker, info in list(us_prices.items())[:10]:
        if not isinstance(info, dict):
            continue
        closes = info.get("closes") or info.get("close") or []
        if isinstance(closes, list) and closes:
            price = closes[-1]
        elif isinstance(closes, (int, float)):
            price = closes
        else:
            price = info.get("price") or info.get("last_price") or "—"
        chg = info.get("change_pct") or info.get("pct_change") or ""
        chg_str = f"{chg:+.2f}%" if isinstance(chg, float) else str(chg)
        chg_color = "#22c55e" if str(chg_str).startswith("+") else "#ef4444"
        price_rows += (
            f"<tr><td><b>{ticker}</b></td><td>{price}</td>"
            f"<td style='color:{chg_color}'>{chg_str}</td></tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>반도체 리포트 {today}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #0f172a; color: #e2e8f0; padding: 24px; }}
  .card {{ background: #1e293b; border-radius: 12px; padding: 20px; margin-bottom: 16px; border: 1px solid #334155; }}
  h1 {{ font-size: 1.6em; color: #f1f5f9; margin-bottom: 4px; }}
  h2 {{ font-size: 1.1em; color: #94a3b8; margin-bottom: 12px; text-transform: uppercase; letter-spacing: 0.05em; }}
  .badge {{ display: inline-block; padding: 4px 12px; border-radius: 20px; font-weight: 700; font-size: 0.9em; }}
  .meta {{ color: #64748b; font-size: 0.85em; margin-top: 6px; }}
  ul {{ padding-left: 20px; line-height: 1.8; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9em; }}
  th {{ background: #0f172a; color: #94a3b8; padding: 8px 10px; text-align: left; font-weight: 600; }}
  td {{ padding: 8px 10px; border-bottom: 1px solid #1e293b; vertical-align: top; }}
  tr:hover td {{ background: #0f172a22; }}
  .scenario {{ padding: 12px; border-radius: 8px; margin-bottom: 8px; }}
  .scenario.base {{ background: #1e40af22; border-left: 3px solid #3b82f6; }}
  .scenario.bull {{ background: #14532d22; border-left: 3px solid #22c55e; }}
  .scenario.bear {{ background: #7f1d1d22; border-left: 3px solid #ef4444; }}
  .label {{ font-weight: 700; font-size: 0.8em; text-transform: uppercase; margin-bottom: 4px; }}
</style>
</head>
<body>

<div class="card">
  <h1>🔬 반도체 섹터 일간 리포트</h1>
  <div class="meta">📅 {today} &nbsp;|&nbsp; 신뢰도 {conf_pct}%</div>
  <div style="margin-top:12px">
    <span class="badge" style="background:{color}22; color:{color}; border:1px solid {color}">{sent_val.upper()}</span>
  </div>
</div>

<div class="card">
  <h2>📋 핵심 요약</h2>
  <ul>{summary_html}</ul>
</div>

{"<div class='card'><h2>📊 주요 주가</h2><table><thead><tr><th>티커</th><th>가격</th><th>등락</th></tr></thead><tbody>" + price_rows + "</tbody></table></div>" if price_rows else ""}

{"<div class='card'><h2>⚡ 핵심 시그널</h2><table><thead><tr><th>시그널</th><th>값</th><th>중요도</th><th>설명</th></tr></thead><tbody>" + signals_rows + "</tbody></table></div>" if signals_rows else ""}

{"<div class='card'><h2>💡 투자 아이디어</h2><table><thead><tr><th>종목</th><th>방향</th><th>기간</th><th>근거</th></tr></thead><tbody>" + ideas_rows + "</tbody></table></div>" if ideas_rows else ""}

<div class="card">
  <h2>🔮 시장 전망</h2>
  <div class="scenario base"><div class="label" style="color:#3b82f6">기본 시나리오</div>{base_txt}</div>
  <div class="scenario bull"><div class="label" style="color:#22c55e">강세 시나리오</div>{bull_txt}</div>
  <div class="scenario bear"><div class="label" style="color:#ef4444">약세 시나리오</div>{bear_txt}</div>
</div>

{"<div class='card'><h2>⚠️ 리스크</h2><ul>" + risks_html + "</ul></div>" if risks_html else ""}

<div class="card" style="font-size:0.8em; color:#475569; text-align:center">
  Generated by Investment Agents — Semiconductor Agent &nbsp;|&nbsp; {today}
</div>
</body>
</html>"""


# ──────────────────────────────────────────────
# CLI 직접 실행 지원
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    import asyncio

    parser = argparse.ArgumentParser(description="반도체 에이전트 실행")
    parser.add_argument("--type",     default="daily", choices=["daily", "weekly", "monthly"])
    parser.add_argument("--no-tg",    action="store_true", help="텔레그램 전송 건너뜀")
    args = parser.parse_args()

    agent  = SemiconductorAgent()
    report = asyncio.run(agent.run(report_type=args.type, send_telegram=not args.no_tg))

    if report:
        print("\n✅ 리포트 생성 완료")
        print(report.to_json(indent=2))
    else:
        print("❌ 리포트 생성 실패")
