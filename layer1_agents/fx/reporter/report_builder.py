"""
layer1_agents/fx/reporter/report_builder.py
Claude 분석 결과 → AgentReport 변환 + HTML 리포트 저장
"""
from __future__ import annotations

import base64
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

logger = logging.getLogger("agent.fx.reporter")

SENTIMENT_MAP = {
    "bullish":         Sentiment.BULLISH,
    "neutral_bullish": Sentiment.BULLISH,
    "neutral":         Sentiment.NEUTRAL,
    "neutral_bearish": Sentiment.BEARISH,
    "bearish":         Sentiment.BEARISH,
    "mixed":           Sentiment.MIXED,
}


def build_daily_report(analysis: dict[str, Any], raw_data: dict) -> AgentReport:
    summary   = analysis.get("summary", ["환율 일간 분석"])[:3]
    sentiment = SENTIMENT_MAP.get(analysis.get("sentiment", "neutral"), Sentiment.NEUTRAL)
    confidence = float(analysis.get("confidence", 0.5))

    # 핵심 시그널: 특이사항 + key_currencies
    signals: list[KeySignal] = []
    for anom in analysis.get("anomalies", [])[:3]:
        signals.append(KeySignal(
            name=anom[:60],
            significance="high",
            description=anom,
        ))
    for kc in analysis.get("key_currencies", [])[:3]:
        pair  = kc.get("pair", "")
        trend = kc.get("trend", "")
        factor = kc.get("key_factor", "")
        signals.append(KeySignal(
            name=f"{pair} {trend}",
            value=kc.get("level"),
            significance="medium",
            description=factor,
        ))

    # 투자 아이디어
    ideas: list[InvestmentIdea] = []
    for item in analysis.get("investment_implications", [])[:5]:
        ideas.append(InvestmentIdea(
            ticker=item.get("instrument", ""),
            direction=item.get("direction", "neutral"),
            rationale=item.get("rationale", ""),
            time_horizon=item.get("timeframe", "1W"),
        ))

    # 리스크
    risks_raw = analysis.get("risks", [])
    risks = [r.get("risk", str(r)) if isinstance(r, dict) else str(r) for r in risks_raw]

    # 전망
    outlook = MarketOutlook(
        base=analysis.get("usd_krw_outlook", ""),
        bull="달러 약세 시나리오",
        bear="달러 강세 시나리오",
    )

    report = AgentReport(
        agent_id="fx",
        report_type=ReportType.DAILY,
        timestamp=now_iso(),
        period=today_str(),
        summary=summary,
        sentiment=sentiment,
        confidence=confidence,
        key_signals=signals,
        market_outlook=outlook,
        investment_ideas=ideas,
        risks=risks,
        telegram_summary=analysis.get("telegram_summary", ""),
    )
    return report


def save_daily_report(report: AgentReport, raw_data: Optional[dict] = None,
                      chart_paths: Optional[list[Path]] = None) -> Optional[str]:
    try:
        report_dict = report.to_dict()

        # 환율 가격 테이블 삽입 (numpy 타입 명시적 변환)
        if raw_data:
            report_dict["prices"] = _build_price_table(raw_data)

        path = save_report_json("fx", "daily", report_dict)
        logger.info(f"FX 일간 리포트 저장: {path}")

        # HTML 리포트 생성
        html_path = _save_html_report(report_dict, raw_data or {}, chart_paths or [])
        if html_path:
            logger.info(f"HTML 리포트 저장: {html_path}")

        return str(path)
    except Exception as e:
        logger.error(f"FX 리포트 저장 실패: {e}")
        return None


# ──────────────────────────────────────────────
# 가격 테이블
# ──────────────────────────────────────────────

def _build_price_table(raw_data: dict) -> list[dict]:
    currencies = raw_data.get("yfinance", {}).get("snapshot", {}).get("currencies", [])
    rows = []
    for c in currencies:
        rows.append({
            "pair":       str(c.get("pair", "")),
            "close":      _to_float(c.get("close")),
            "change_pct": _to_float(c.get("change_pct")),
            "trend_5d":   _to_float(c.get("trend_5d")),
            "trend_20d":  _to_float(c.get("trend_20d")),
            "is_anomaly": bool(c.get("is_anomaly", False)),  # numpy.bool_ → Python bool
        })
    return rows


def _to_float(val) -> Optional[float]:
    """numpy float / int → Python float 변환."""
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


# ──────────────────────────────────────────────
# HTML 리포트
# ──────────────────────────────────────────────

def _save_html_report(report_dict: dict, raw_data: dict,
                      chart_paths: list[Path]) -> Optional[Path]:
    try:
        today = today_str()
        html_dir = Path("outputs") / "daily" / today
        html_dir.mkdir(parents=True, exist_ok=True)
        html_path = html_dir / "fx_report.html"
        html_content = _build_html(report_dict, raw_data, chart_paths, today)
        html_path.write_text(html_content, encoding="utf-8")
        return html_path
    except Exception as e:
        logger.warning(f"HTML 생성 실패: {e}")
        return None


def _build_html(data: dict, raw_data: dict, chart_paths: list[Path], today: str) -> str:
    SENT_COLOR = {"bullish": "#22c55e", "bearish": "#ef4444",
                  "neutral": "#94a3b8", "mixed": "#f59e0b"}
    sent  = data.get("sentiment", "neutral")
    conf  = data.get("confidence", 0)
    color = SENT_COLOR.get(sent, "#94a3b8")

    # 가격 테이블
    prices_html = ""
    prices = data.get("prices", [])
    if prices:
        rows = ""
        for p in prices:
            cp  = p.get("change_pct", 0) or 0
            t5  = p.get("trend_5d",   0) or 0
            t20 = p.get("trend_20d",  0) or 0
            cp_color  = "#22c55e" if cp  > 0 else ("#ef4444" if cp  < 0 else "#94a3b8")
            t5_color  = "#22c55e" if t5  > 0 else ("#ef4444" if t5  < 0 else "#94a3b8")
            t20_color = "#22c55e" if t20 > 0 else ("#ef4444" if t20 < 0 else "#94a3b8")
            anom = " ⚠️" if p.get("is_anomaly") else ""
            rows += f"""<tr>
  <td><strong>{p.get('pair','')}{anom}</strong></td>
  <td style="text-align:right">{p.get('close','')}</td>
  <td style="color:{cp_color};text-align:right;font-weight:600">{f"{cp:+.2f}%" if cp else "-"}</td>
  <td style="color:{t5_color};text-align:right">{f"{t5:+.2f}%" if t5 else "-"}</td>
  <td style="color:{t20_color};text-align:right">{f"{t20:+.2f}%" if t20 else "-"}</td>
</tr>"""
        prices_html = f"""
<div class="card">
  <h3>💱 환율 현황</h3>
  <table>
    <thead><tr style="color:#64748b;font-size:0.82rem">
      <th>통화쌍</th><th style="text-align:right">종가</th>
      <th style="text-align:right">일변동</th>
      <th style="text-align:right">5일추세</th>
      <th style="text-align:right">20일추세</th>
    </tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""

    # 차트
    charts_html = ""
    if chart_paths:
        cards = ""
        for path in chart_paths:
            if not Path(path).exists():
                continue
            try:
                b64 = base64.b64encode(Path(path).read_bytes()).decode()
                cards += f'<div class="chart-card"><img src="data:image/png;base64,{b64}"></div>'
            except Exception:
                pass
        if cards:
            charts_html = f'<div class="card"><h3>📈 환율 추이 차트</h3><div class="chart-grid">{cards}</div></div>'

    # 요약
    summary_html = "".join(f"<li>{s}</li>" for s in data.get("summary", []))

    # 특이사항
    anomalies = raw_data.get("yfinance", {}).get("anomalies", [])
    anomalies_html = ""
    if anomalies:
        items = "".join(f"<li>{a}</li>" for a in anomalies)
        anomalies_html = f'<div class="card"><h3>🚨 특이사항</h3><ul>{items}</ul></div>'

    # 텔레그램 요약
    tg = data.get("telegram_summary", "").replace("\n", "<br>")

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>환율 리포트 {today}</title>
<style>
  body {{ font-family:'Segoe UI',sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
  .wrap {{ max-width:960px; margin:0 auto; }}
  .card {{ background:#1e293b; border-radius:12px; padding:24px; margin-bottom:20px; border:1px solid #334155; }}
  h1 {{ margin:0 0 4px; font-size:1.6rem; }}
  h2 {{ color:#94a3b8; font-size:1rem; margin:0 0 16px; font-weight:400; }}
  h3 {{ color:#7dd3fc; border-bottom:1px solid #334155; padding-bottom:8px; margin-top:0; }}
  .badge {{ display:inline-block; padding:6px 16px; border-radius:999px; font-weight:700; font-size:1.1rem; color:#fff; background:{color}; margin-right:12px; }}
  .conf {{ color:#94a3b8; font-size:1rem; }}
  ul {{ margin:0; padding-left:20px; line-height:1.9; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.92rem; }}
  th,td {{ padding:8px 10px; border-bottom:1px solid #334155; }}
  tr:last-child td {{ border-bottom:none; }}
  .tg-box {{ background:#0f172a; border-radius:8px; padding:16px; line-height:1.8; white-space:pre-wrap; }}
  .chart-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:12px; }}
  .chart-card img {{ width:100%; border-radius:8px; }}
  .disclaimer {{ background:#1e293b; border:1px solid #334155; border-radius:8px; padding:10px 16px; font-size:0.8rem; color:#64748b; margin-bottom:20px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>💱 환율 에이전트 리포트</h1>
    <h2>📅 {today} | DAILY</h2>
    <span class="badge">{sent.upper()}</span>
    <span class="conf">신뢰도 {conf*100:.0f}%</span>
  </div>
  <div class="disclaimer">본 리포트는 정보 제공 목적이며 투자 권유가 아닙니다.</div>
  {prices_html}
  {charts_html}
  <div class="card"><h3>📝 요약</h3><ul>{summary_html}</ul></div>
  {anomalies_html}
  {"" if not tg else f'<div class="card"><h3>📱 텔레그램 요약</h3><div class="tg-box">{tg}</div></div>'}
</div>
</body>
</html>"""
