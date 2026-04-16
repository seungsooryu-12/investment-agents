"""
layer1_agents/geopolitics/reporter/report_builder.py
Claude 분석 결과 → AgentReport 변환 + HTML 리포트 저장
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from shared.schema import (
    AgentReport, KeySignal, InvestmentIdea, MarketOutlook,
    ReportType, Sentiment,
)
from shared.utils import get_output_path, save_report_json, today_str, now_iso, period_label

logger = logging.getLogger("agent.geopolitics.reporter")

SENTIMENT_MAP = {
    "bullish":  Sentiment.BULLISH,
    "bearish":  Sentiment.BEARISH,
    "neutral":  Sentiment.NEUTRAL,
    "mixed":    Sentiment.MIXED,
}

# 지정학 리스크 레벨 → 색상
RISK_COLOR = {
    "low":    "#22c55e",
    "medium": "#f59e0b",
    "high":   "#ef4444",
}

RISK_LEVEL_LABEL = {
    range(0, 4):  ("low",    "낮음"),
    range(4, 7):  ("medium", "보통"),
    range(7, 11): ("high",   "높음"),
}


def _risk_level_to_str(level: int) -> tuple[str, str]:
    for r, (key, label) in RISK_LEVEL_LABEL.items():
        if level in r:
            return key, label
    return "medium", "보통"


def build_report(
    analysis: dict[str, Any],
    raw_data: dict,
    report_type: str = "daily",
) -> AgentReport:
    """Claude 분석 결과 → AgentReport 변환"""
    summary   = analysis.get("summary", ["지정학 분석"])[:3]
    sentiment = SENTIMENT_MAP.get(analysis.get("sentiment", "neutral"), Sentiment.NEUTRAL)
    confidence = float(analysis.get("confidence", 0.5))

    # ── 핵심 시그널: 지역별 리스크 + 시장 신호 ──
    signals: list[KeySignal] = []

    overall_risk = analysis.get("overall_risk_level", 5)
    risk_key, risk_label = _risk_level_to_str(overall_risk)
    signals.append(KeySignal(
        name="종합 지정학 리스크",
        value=overall_risk,
        unit="/10",
        change=analysis.get("risk_trend", "유지"),
        significance="high" if overall_risk >= 7 else ("medium" if overall_risk >= 4 else "low"),
        description=f"전반적 지정학 리스크 레벨 {overall_risk}/10 ({risk_label})",
    ))

    for reg in analysis.get("regional_risks", []):
        region = reg.get("region", "")
        rl     = reg.get("risk_level", 5)
        event  = reg.get("key_event", "")
        rl_key, _ = _risk_level_to_str(rl)
        signals.append(KeySignal(
            name=f"{region} 리스크",
            value=rl,
            unit="/10",
            change=reg.get("trend", "유지"),
            significance=rl_key,
            description=event[:120],
        ))

    # ── 해협 리스크 시그널 ──
    for strait in analysis.get("strait_risks", []):
        sname = strait.get("strait", "")
        sl    = strait.get("risk_level", 5)
        sl_key, _ = _risk_level_to_str(sl)
        signals.append(KeySignal(
            name=f"해협: {sname}",
            value=sl,
            unit="/10",
            significance=sl_key,
            description=strait.get("key_threat", strait.get("chokepoint_status", ""))[:120],
        ))

    for sig in analysis.get("market_signals", [])[:3]:
        signals.append(KeySignal(
            name=sig.get("asset", ""),
            change=sig.get("signal", ""),
            significance="medium",
            description=sig.get("interpretation", ""),
        ))

    # ── 투자 아이디어 ──
    ideas: list[InvestmentIdea] = []
    impl_key = "investment_implications" if "investment_implications" in analysis else "investment_ideas"
    for item in analysis.get(impl_key, [])[:5]:
        ideas.append(InvestmentIdea(
            ticker=item.get("instrument", ""),
            name=item.get("instrument", ""),
            direction=item.get("direction", "neutral"),
            rationale=item.get("rationale", ""),
            time_horizon=item.get("timeframe", "1W"),
        ))

    # ── 리스크 ──
    risks_raw = analysis.get("risks", [])
    risks = [
        r.get("risk", str(r)) if isinstance(r, dict) else str(r)
        for r in risks_raw
    ]

    # ── 시나리오 ──
    sc = analysis.get("scenario", {})
    outlook = MarketOutlook(
        base=sc.get("base", analysis.get("next_week_outlook", {}).get("risk_outlook", "")),
        bull=sc.get("bull", ""),
        bear=sc.get("bear", ""),
    )

    # ── 데이터 출처 ──
    raw_refs = [
        "GDELT:geopolitics",
        "RSS:reuters,bbc,ap",
        "yfinance:GLD,GC=F,CL=F,ITA,EWY,EWT,^VIX",
    ]

    report = AgentReport(
        agent_id="geopolitics",
        report_type=ReportType(report_type),
        timestamp=now_iso(),
        period=period_label(report_type),
        summary=summary,
        sentiment=sentiment,
        confidence=confidence,
        key_signals=signals,
        market_outlook=outlook,
        investment_ideas=ideas,
        risks=risks,
        telegram_summary=analysis.get("telegram_summary", ""),
        raw_data_refs=raw_refs,
    )
    return report


def save_report(
    report: AgentReport,
    raw_data: Optional[dict] = None,
    analysis: Optional[dict] = None,
) -> Optional[str]:
    """리포트 JSON + HTML 저장"""
    try:
        report_dict = report.to_dict()
        path = save_report_json("geopolitics", report.report_type.value, report_dict)
        logger.info(f"지정학 리포트 저장: {path}")

        # HTML 리포트
        html_path = _save_html_report(report_dict, raw_data or {}, analysis or {})
        if html_path:
            logger.info(f"지정학 HTML 리포트 저장: {html_path}")

        return str(path)
    except Exception as e:
        logger.error(f"지정학 리포트 저장 실패: {e}")
        return None


# ──────────────────────────────────────────────
# HTML 리포트 생성
# ──────────────────────────────────────────────

def _save_html_report(
    report_dict: dict, raw_data: dict, analysis: dict
) -> Optional[Path]:
    try:
        today = today_str()
        html_dir  = Path("outputs") / "daily" / today
        html_dir.mkdir(parents=True, exist_ok=True)
        html_path = html_dir / "geopolitics_report.html"
        html_content = _build_html(report_dict, raw_data, analysis, today)
        html_path.write_text(html_content, encoding="utf-8")
        return html_path
    except Exception as e:
        logger.warning(f"HTML 생성 실패: {e}")
        return None


def _build_html(
    data: dict, raw_data: dict, analysis: dict, today: str
) -> str:
    SENT_COLOR = {
        "bullish": "#22c55e",
        "bearish": "#ef4444",
        "neutral": "#94a3b8",
        "mixed":   "#f59e0b",
    }
    sent  = data.get("sentiment", "neutral")
    conf  = data.get("confidence", 0)
    color = SENT_COLOR.get(sent, "#94a3b8")

    # 종합 리스크 레벨
    overall_risk = analysis.get("overall_risk_level", 5)
    risk_key, risk_label = _risk_level_to_str(overall_risk)
    risk_color = RISK_COLOR.get(risk_key, "#f59e0b")

    # 지역별 리스크 테이블
    regional_rows = ""
    for idx, reg in enumerate(analysis.get("regional_risks", []), 1):
        rl = reg.get("risk_level", 5)
        rk, rl_label = _risk_level_to_str(rl)
        rc = RISK_COLOR.get(rk, "#f59e0b")
        trend = reg.get("trend", "유지")
        trend_icon = "↑" if trend == "악화" else ("↓" if trend == "개선" else "→")
        trend_color = "#ef4444" if trend == "악화" else ("#22c55e" if trend == "개선" else "#94a3b8")
        event = reg.get("key_event", "")[:90]
        impact = reg.get("market_impact", "")[:70]
        rank = reg.get("rank", idx)
        regional_rows += f"""<tr>
  <td style="text-align:center;color:#64748b;font-weight:600">{rank}</td>
  <td><strong>{reg.get("region","")}</strong></td>
  <td style="text-align:center;font-weight:700;color:{rc}">{rl}/10</td>
  <td style="text-align:center;color:{trend_color}">{trend_icon} {trend}</td>
  <td style="font-size:0.85rem;color:#94a3b8">{event}</td>
  <td style="font-size:0.85rem;color:#7dd3fc">{impact}</td>
</tr>"""

    regional_html = f"""
<div class="card">
  <h3>🌍 세계 10대 분쟁지역 리스크 현황</h3>
  <table>
    <thead><tr style="color:#64748b;font-size:0.82rem">
      <th style="text-align:center">#</th>
      <th>지역</th><th style="text-align:center">리스크</th>
      <th style="text-align:center">추세</th>
      <th>핵심 이벤트</th><th>시장 영향</th>
    </tr></thead>
    <tbody>{regional_rows}</tbody>
  </table>
</div>""" if regional_rows else ""

    # 해협 리스크 테이블
    strait_rows = ""
    for s in analysis.get("strait_risks", []):
        sl = s.get("risk_level", 5)
        sk, sl_label = _risk_level_to_str(sl)
        sc_color = RISK_COLOR.get(sk, "#f59e0b")
        korea_imp = s.get("korea_impact", "")[:70]
        threat    = s.get("key_threat", "")[:60]
        status    = s.get("chokepoint_status", "")[:70]
        strait_rows += f"""<tr>
  <td><strong>{s.get("strait","")}</strong></td>
  <td style="font-size:0.8rem;color:#64748b">{s.get("volume","")}</td>
  <td style="text-align:center;font-weight:700;color:{sc_color}">{sl}/10</td>
  <td style="font-size:0.82rem;color:#f87171">{threat}</td>
  <td style="font-size:0.82rem;color:#94a3b8">{status}</td>
  <td style="font-size:0.82rem;color:#7dd3fc">{korea_imp}</td>
</tr>"""

    strait_html = f"""
<div class="card">
  <h3>🚢 6대 글로벌 해협 리스크 현황</h3>
  <table>
    <thead><tr style="color:#64748b;font-size:0.82rem">
      <th>해협</th><th>물동량</th><th style="text-align:center">리스크</th>
      <th>주요 위협</th><th>현재 상황</th><th>한국 영향</th>
    </tr></thead>
    <tbody>{strait_rows}</tbody>
  </table>
</div>""" if strait_rows else ""

    # 자산 시그널
    asset_rows = ""
    for sig in analysis.get("market_signals", []):
        signal_type = sig.get("signal", "")
        sig_color = (
            "#22c55e" if "급등" in signal_type
            else ("#ef4444" if "급락" in signal_type else "#94a3b8")
        )
        asset_rows += f"""<tr>
  <td><strong>{sig.get("asset","")}</strong></td>
  <td style="color:{sig_color};font-weight:600">{signal_type}</td>
  <td style="color:#94a3b8;font-size:0.85rem">{sig.get("interpretation","")[:80]}</td>
</tr>"""

    asset_html = f"""
<div class="card">
  <h3>📈 지정학 관련 자산 시그널</h3>
  <table>
    <thead><tr style="color:#64748b;font-size:0.82rem">
      <th>자산</th><th>신호</th><th>지정학적 해석</th>
    </tr></thead>
    <tbody>{asset_rows}</tbody>
  </table>
</div>""" if asset_rows else ""

    # 한국 영향
    korea = analysis.get("korea_impact", {})
    korea_html = ""
    if korea:
        kl = korea.get("risk_level", 5)
        kk, kl_label = _risk_level_to_str(kl)
        kc = RISK_COLOR.get(kk, "#f59e0b")
        sectors = ", ".join(korea.get("key_sectors", []))
        korea_html = f"""
<div class="card">
  <h3>🇰🇷 한국 시장 영향 분석</h3>
  <p><strong>한국 관련 지정학 리스크:</strong> <span style="color:{kc};font-weight:700">{kl}/10 ({kl_label})</span></p>
  <p><strong>KOSPI 전망:</strong> {korea.get("kospi_outlook","")}</p>
  <p><strong>원화 전망:</strong> {korea.get("krw_outlook","")}</p>
  {"<p><strong>주목 섹터:</strong> "+sectors+"</p>" if sectors else ""}
</div>"""

    # 투자 아이디어
    ideas_html = ""
    impl_key = "investment_implications" if "investment_implications" in analysis else "investment_ideas"
    ideas = analysis.get(impl_key, [])
    if ideas:
        idea_rows = ""
        for idea in ideas:
            d = idea.get("direction", "")
            d_color = (
                "#22c55e" if d == "long"
                else ("#ef4444" if d == "short" else "#f59e0b")
            )
            conf_val = idea.get("confidence", 0)
            idea_rows += f"""<tr>
  <td><strong>{idea.get("instrument","")}</strong></td>
  <td style="color:{d_color};font-weight:700;text-align:center">{d.upper()}</td>
  <td style="font-size:0.85rem">{idea.get("rationale","")[:80]}</td>
  <td style="text-align:center;color:#94a3b8">{idea.get("timeframe","")}</td>
  <td style="text-align:center">{conf_val*100:.0f}%</td>
</tr>"""
        ideas_html = f"""
<div class="card">
  <h3>💡 투자 시사점</h3>
  <table>
    <thead><tr style="color:#64748b;font-size:0.82rem">
      <th>자산</th><th style="text-align:center">방향</th>
      <th>근거</th><th style="text-align:center">기간</th><th style="text-align:center">신뢰도</th>
    </tr></thead>
    <tbody>{idea_rows}</tbody>
  </table>
</div>"""

    # 요약
    summary_html = "".join(f"<li>{s}</li>" for s in data.get("summary", []))

    # 시나리오
    sc = analysis.get("scenario", {})
    scenario_html = ""
    if sc:
        scenario_html = f"""
<div class="card">
  <h3>🔭 시나리오 분석</h3>
  <p><span style="color:#94a3b8">🟡 기본 (60%):</span> {sc.get("base","")}</p>
  <p><span style="color:#22c55e">🟢 완화 (20%):</span> {sc.get("bull","")}</p>
  <p><span style="color:#ef4444">🔴 위기 (20%):</span> {sc.get("bear","")}</p>
</div>"""

    # Watchlist
    watchlist_rows = ""
    for w in analysis.get("watchlist", []):
        watchlist_rows += f"""<tr>
  <td><strong>{w.get("event","")}</strong></td>
  <td style="text-align:center;color:#f59e0b">{w.get("deadline","")}</td>
  <td style="font-size:0.85rem;color:#94a3b8">{w.get("impact","")[:80]}</td>
</tr>"""
    watchlist_html = f"""
<div class="card">
  <h3>👁️ 모니터링 워치리스트</h3>
  <table>
    <thead><tr style="color:#64748b;font-size:0.82rem">
      <th>이벤트</th><th style="text-align:center">시한</th><th>예상 영향</th>
    </tr></thead>
    <tbody>{watchlist_rows}</tbody>
  </table>
</div>""" if watchlist_rows else ""

    # 텔레그램 요약
    tg = data.get("telegram_summary", "").replace("\n", "<br>")

    # 리스크 신호 (자산 데이터에서)
    risk_signals = raw_data.get("assets", {}).get("risk_signals", [])
    signal_items = ""
    for sig in risk_signals:
        sev = sig.get("severity", "")
        icon = "🔴" if sev == "high" else "🟡"
        signal_items += f"<li>{icon} {sig.get('description','')}</li>"
    signals_html = (
        f'<div class="card"><h3>🚨 자동 감지 리스크 시그널</h3><ul>{signal_items}</ul></div>'
        if signal_items else ""
    )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>지정학 리포트 {today}</title>
<style>
  body {{ font-family:'Segoe UI',sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
  .wrap {{ max-width:1100px; margin:0 auto; }}
  .card {{ background:#1e293b; border-radius:12px; padding:24px; margin-bottom:20px; border:1px solid #334155; }}
  h1 {{ margin:0 0 4px; font-size:1.6rem; }}
  h2 {{ color:#94a3b8; font-size:1rem; margin:0 0 16px; font-weight:400; }}
  h3 {{ color:#7dd3fc; border-bottom:1px solid #334155; padding-bottom:8px; margin-top:0; }}
  .badge {{ display:inline-block; padding:6px 16px; border-radius:999px; font-weight:700; font-size:1.1rem; color:#fff; background:{color}; margin-right:12px; }}
  .risk-badge {{ display:inline-block; padding:6px 16px; border-radius:999px; font-weight:700; font-size:1.1rem; color:#fff; background:{risk_color}; margin-right:12px; }}
  .conf {{ color:#94a3b8; font-size:1rem; }}
  ul {{ margin:0; padding-left:20px; line-height:1.9; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.92rem; }}
  th,td {{ padding:8px 10px; border-bottom:1px solid #334155; text-align:left; }}
  tr:last-child td {{ border-bottom:none; }}
  .tg-box {{ background:#0f172a; border-radius:8px; padding:16px; line-height:1.8; white-space:pre-wrap; }}
  .disclaimer {{ background:#1e293b; border:1px solid #334155; border-radius:8px; padding:10px 16px; font-size:0.8rem; color:#64748b; margin-bottom:20px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>🌐 지정학 리스크 에이전트 리포트</h1>
    <h2>📅 {today} | {data.get("report_type","DAILY").upper()}</h2>
    <span class="badge">{sent.upper()}</span>
    <span class="risk-badge">리스크 {overall_risk}/10 ({risk_label})</span>
    <span class="conf">신뢰도 {conf*100:.0f}%</span>
  </div>
  <div class="disclaimer">본 리포트는 정보 제공 목적이며 투자 권유가 아닙니다. 지정학 분석은 불확실성이 높습니다.</div>

  <div class="card"><h3>📝 핵심 요약</h3><ul>{summary_html}</ul></div>
  {signals_html}
  {regional_html}
  {strait_html}
  {asset_html}
  {korea_html}
  {scenario_html}
  {ideas_html}
  {watchlist_html}
  {"" if not tg else f'<div class="card"><h3>📱 텔레그램 요약</h3><div class="tg-box">{tg}</div></div>'}
</div>
</body>
</html>"""
