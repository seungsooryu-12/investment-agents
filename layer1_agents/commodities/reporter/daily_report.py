"""
일간 리포트 생성 (JSON + 텍스트)
Claude 분석 결과를 AgentReport + 저장용 JSON으로 변환
"""

import json
import logging
from pathlib import Path
from typing import Any, Optional
from datetime import datetime

from shared.schema import (
    AgentReport,
    KeySignal,
    InvestmentIdea,
    MarketOutlook,
    ReportType,
    Sentiment,
)
from shared.utils import (
    get_output_path,
    save_report_json,
    today_str,
    now_iso,
    period_label,
)

logger = logging.getLogger("agent.commodities.daily_report")

# 티커 → (한글명, 단위) 매핑
_TICKER_META: dict[str, tuple[str, str]] = {
    "CL=F":  ("WTI 원유",    "$/bbl"),
    "BZ=F":  ("브렌트유",    "$/bbl"),
    "NG=F":  ("천연가스",    "$/MMBtu"),
    "RB=F":  ("휘발유",      "$/gal"),
    "GC=F":  ("금",          "$/oz"),
    "SI=F":  ("은",          "$/oz"),
    "PL=F":  ("백금",        "$/oz"),
    "HG=F":  ("구리",        "$/lb"),
    "ALI=F": ("알루미늄",    "$/t"),
    "ZC=F":  ("옥수수",      "¢/bu"),
    "ZW=F":  ("밀",          "¢/bu"),
    "ZS=F":  ("대두",        "¢/bu"),
    "MTF=F": ("석탄",        "$/t"),
}

# sentiment 매핑 (Claude 응답 → Sentiment enum)
SENTIMENT_MAP = {
    "bullish":          Sentiment.BULLISH,
    "neutral_bullish":  Sentiment.BULLISH,    # mixed에 가까우나 bullish 쪽
    "neutral":          Sentiment.NEUTRAL,
    "neutral_bearish":  Sentiment.BEARISH,    # mixed에 가까우나 bearish 쪽
    "bearish":          Sentiment.BEARISH,
    "mixed":            Sentiment.MIXED,
}


def build_daily_report(
    analysis: dict[str, Any],
    raw_data: dict[str, Any],
    event_analysis: Optional[dict[str, Any]] = None,
) -> AgentReport:
    """일간 분석 결과로 AgentReport 생성"""

    # 기본값
    period = today_str()
    timestamp = now_iso()

    # summary 구성
    summary = _build_summary(analysis)

    # sentiment 파싱
    raw_sentiment = analysis.get("sentiment", "neutral")
    sentiment = SENTIMENT_MAP.get(raw_sentiment, Sentiment.NEUTRAL)

    # confidence
    confidence = analysis.get("confidence", 0.5)
    if isinstance(confidence, str):
        try:
            confidence = float(confidence)
        except ValueError:
            confidence = 0.5

    # key_signals
    key_signals = _build_key_signals(analysis)

    # market_outlook
    outlook_data = analysis.get("investment_implications", {})
    if not outlook_data:
        outlook_data = analysis.get("market_outlook", {})
    market_outlook = MarketOutlook(
        base=outlook_data.get("base", ""),
        bull=outlook_data.get("bull", ""),
        bear=outlook_data.get("bear", ""),
    )

    # investment_ideas
    investment_ideas = _build_investment_ideas(analysis)

    # risks
    risks = analysis.get("risks", [])
    monitoring = analysis.get("monitoring_points", [])
    if monitoring:
        risks = risks + [f"모니터링: {m}" for m in monitoring]

    # telegram_summary
    telegram_summary = analysis.get("telegram_summary", "")
    if not telegram_summary:
        telegram_summary = "; ".join(summary)[:300]

    # raw_data_refs
    raw_refs = [
        f"yfinance:commodities_futures",
        f"eia:crude_inventory",
        f"usda:wasde",
    ]

    report = AgentReport(
        agent_id="commodities",
        report_type=ReportType.DAILY,
        timestamp=timestamp,
        period=period,
        summary=summary,
        sentiment=sentiment,
        confidence=confidence,
        key_signals=key_signals,
        market_outlook=market_outlook,
        investment_ideas=investment_ideas,
        risks=risks,
        telegram_summary=telegram_summary,
        raw_data_refs=raw_refs,
    )

    # 이벤트 심층 분석이 있으면 raw_data에 추가
    if event_analysis:
        report.raw_data = {
            "daily_analysis": analysis,
            "event_analysis": event_analysis,
        }
    else:
        report.raw_data = {"daily_analysis": analysis}

    return report


def _build_summary(analysis: dict[str, Any]) -> list[str]:
    """3줄 요약 생성"""
    summary = []

    snapshot = analysis.get("snapshot", {})
    if snapshot:
        # 에너지 + 귀금속 요약
        energy = snapshot.get("energy", "")
        precious = snapshot.get("precious_metals", "")
        if energy:
            summary.append(energy[:100])
        if precious:
            summary.append(precious[:100])

    # 핵심 이벤트 요약
    events = analysis.get("key_events", [])
    if events:
        first_event = events[0]
        event_text = first_event.get("event", "") if isinstance(first_event, dict) else str(first_event)
        summary.append(event_text[:100])

    # 3줄 미만이면 supply_demand나 macro로 채움
    if len(summary) < 3:
        sd = analysis.get("supply_demand", "")
        if sd:
            sd_str = sd.get("summary", str(sd)) if isinstance(sd, dict) else str(sd)
            summary.append(sd_str[:100])
    if len(summary) < 3:
        macro = analysis.get("macro_linkage", "")
        if macro:
            macro_str = macro.get("usd_impact", str(macro)) if isinstance(macro, dict) else str(macro)
            summary.append(macro_str[:100])

    # 최소 1줄 보장
    if not summary:
        summary = ["원자재 시장 일간 분석"]

    return summary[:3]


def _build_key_signals(analysis: dict[str, Any]) -> list[KeySignal]:
    """주요 시그널 리스트 생성"""
    signals = []

    # key_events에서 시그널 추출
    events = analysis.get("key_events", [])
    for event in events[:5]:
        if isinstance(event, dict):
            signals.append(KeySignal(
                name=event.get("event", "Unknown"),
                value=event.get("impact", ""),
                unit="",
                change="",
                significance="high" if event.get("duration") == "structural" else "medium",
                description=event.get("impact", ""),
            ))
        elif isinstance(event, str):
            signals.append(KeySignal(
                name=event,
                value="",
                unit="",
                change="",
                significance="medium",
                description=event,
            ))

    return signals


def _build_investment_ideas(analysis: dict[str, Any]) -> list[InvestmentIdea]:
    """투자 아이디어 리스트 생성"""
    ideas = []

    # 분석 결과에서 직접 추출 시도
    raw_ideas = analysis.get("investment_ideas", [])

    for idea in raw_ideas:
        if isinstance(idea, dict):
            ideas.append(InvestmentIdea(
                ticker=idea.get("ticker", ""),
                name=idea.get("name", ""),
                direction=idea.get("direction", "neutral"),
                rationale=idea.get("rationale", ""),
                time_horizon=idea.get("time_horizon", "1W"),
                target_price=idea.get("target_price"),
                stop_loss=idea.get("stop_loss"),
            ))
        elif isinstance(idea, str):
            ideas.append(InvestmentIdea(
                ticker="",
                name="",
                direction="neutral",
                rationale=idea,
                time_horizon="1W",
            ))

    return ideas


def compute_price_table(raw_data: dict) -> list[dict]:
    """
    yfinance futures 데이터에서 원자재별 현재가 및 1D/1W/1M 변동률을 계산한다.

    반환 형식:
        [{"ticker": "CL=F", "name": "WTI 원유", "unit": "$/bbl",
          "price": 70.5, "1d_pct": 1.2, "1w_pct": -0.8, "1m_pct": 3.4}, ...]
    """
    futures_data: dict = raw_data.get("yfinance", {}).get("futures", {})
    rows: list[dict] = []

    for ticker, meta_tuple in _TICKER_META.items():
        name, unit = meta_tuple
        data = futures_data.get(ticker)
        if not data:
            continue

        closes = data.get("close", [])
        n = len(closes)
        if n < 2:
            continue

        price = closes[-1]

        def pct(idx: int) -> Optional[float]:
            """closes[-1] 대비 closes[idx] 변동률 (%)"""
            if abs(idx) >= n or closes[idx] == 0:
                return None
            return round((closes[-1] - closes[idx]) / closes[idx] * 100, 2)

        rows.append({
            "ticker":  ticker,
            "name":    name,
            "unit":    unit,
            "price":   round(price, 4),
            "1d_pct":  pct(-2),          # 전일 대비
            "1w_pct":  pct(-6),          # 5 거래일 전 대비
            "1m_pct":  pct(-22),         # 22 거래일 전 대비 (없으면 None)
        })

    return rows


def save_daily_report(
    report: AgentReport,
    raw_data: Optional[dict] = None,
) -> Optional[str]:
    """일간 리포트를 JSON 파일로 저장 (가격 테이블 포함)"""

    try:
        report_dict = report.to_dict()

        # 가격 테이블 삽입
        if raw_data:
            report_dict["prices"] = compute_price_table(raw_data)

        path = save_report_json(
            agent_id="commodities",
            report_type="daily",
            data=report_dict,
        )
        logger.info(f"일간 리포트 저장 완료: {path}")

        # HTML 리포트 생성
        html_path = _save_html_report(report_dict, today_str())
        if html_path:
            logger.info(f"HTML 리포트 저장: {html_path}")

        # raw_data 별도 저장
        if raw_data:
            raw_path = get_output_path("commodities", "daily", period_label("daily"), ext="raw.json")
            with open(raw_path, "w", encoding="utf-8") as f:
                json.dump(raw_data, f, ensure_ascii=False, indent=2, default=str)
            logger.info(f"원시 데이터 저장: {raw_path}")

        return str(path)
    except Exception as e:
        logger.error(f"일간 리포트 저장 실패: {e}")
        return None


# ──────────────────────────────────────────────
# HTML 리포트
# ──────────────────────────────────────────────

def _save_html_report(report_dict: dict, today: str) -> Optional[Path]:
    try:
        from pathlib import Path as _Path
        html_dir = _Path("outputs") / "daily" / today
        html_dir.mkdir(parents=True, exist_ok=True)
        html_path = html_dir / "commodities_report.html"
        html_path.write_text(_build_html(report_dict, today), encoding="utf-8")
        return html_path
    except Exception as e:
        logger.warning(f"원자재 HTML 생성 실패: {e}")
        return None


def _build_html(data: dict, today: str) -> str:
    SENT_COLOR = {
        "bullish": "#22c55e", "bearish": "#ef4444",
        "neutral": "#94a3b8", "mixed": "#f59e0b",
    }
    sent  = data.get("sentiment", "neutral")
    conf  = data.get("confidence", 0)
    color = SENT_COLOR.get(sent, "#94a3b8")

    # ── 가격 테이블 ──────────────────────────────
    CATEGORY = {
        "⚡ 에너지":  ["WTI 원유", "브렌트유", "천연가스", "휘발유"],
        "✨ 귀금속":  ["금", "은", "백금"],
        "🔩 산업금속": ["구리", "알루미늄"],
        "🌾 농산물":  ["옥수수", "밀", "대두"],
    }
    name_to_row = {p.get("name", ""): p for p in data.get("prices", [])}

    price_sections = ""
    for cat_label, names in CATEGORY.items():
        rows_html = ""
        for name in names:
            p = name_to_row.get(name)
            if not p:
                continue
            d1  = p.get("1d_pct")
            w1  = p.get("1w_pct")
            m1  = p.get("1m_pct")

            def _cell(v):
                if v is None:
                    return '<td style="text-align:right;color:#64748b">—</td>'
                c = "#22c55e" if v > 0 else ("#ef4444" if v < 0 else "#94a3b8")
                arrow = "▲" if v > 0 else ("▼" if v < 0 else "")
                return f'<td style="text-align:right;color:{c};font-weight:600">{arrow}{abs(v):.2f}%</td>'

            rows_html += f"""<tr>
  <td><strong>{name}</strong><span style="color:#64748b;font-size:0.8rem;margin-left:6px">{p.get('unit','')}</span></td>
  <td style="text-align:right;font-variant-numeric:tabular-nums">{p.get('price','')}</td>
  {_cell(d1)}{_cell(w1)}{_cell(m1)}
</tr>"""

        if rows_html:
            price_sections += f"""
<div class="cat-label">{cat_label}</div>
<table>
  <thead><tr style="color:#64748b;font-size:0.78rem">
    <th>품목</th>
    <th style="text-align:right">현재가</th>
    <th style="text-align:right">일간</th>
    <th style="text-align:right">주간</th>
    <th style="text-align:right">월간</th>
  </tr></thead>
  <tbody>{rows_html}</tbody>
</table>"""

    prices_html = (
        f'<div class="card"><h3>📊 원자재 가격 현황</h3>{price_sections}</div>'
        if price_sections else ""
    )

    # ── 요약 ────────────────────────────────────
    summary_html = "".join(f"<li>{s}</li>" for s in data.get("summary", []))

    # ── 핵심 시그널 ──────────────────────────────
    signals = data.get("key_signals", [])
    signals_html = ""
    if signals:
        items = ""
        for s in signals[:6]:
            sig_color = "#f59e0b" if s.get("significance") == "high" else "#7dd3fc"
            items += f'<li><span style="color:{sig_color}">●</span> <strong>{s.get("name","")}</strong>'
            if s.get("description"):
                items += f' — {s["description"]}'
            items += "</li>"
        signals_html = f'<div class="card"><h3>📡 핵심 시그널</h3><ul>{items}</ul></div>'

    # ── 투자 아이디어 ────────────────────────────
    ideas = data.get("investment_ideas", [])
    ideas_html = ""
    if ideas:
        items = ""
        for idea in ideas[:4]:
            d = idea.get("direction", "neutral")
            arrow = "📈" if d == "long" else ("📉" if d == "short" else "➡️")
            items += f"""<li>{arrow} <strong>{idea.get('ticker','')}</strong>
  {f"({idea.get('name','')})" if idea.get('name') else ''} — {idea.get('rationale','')}</li>"""
        ideas_html = f'<div class="card"><h3>💡 투자 아이디어</h3><ul>{items}</ul></div>'

    # ── 리스크 ───────────────────────────────────
    risks = data.get("risks", [])
    risks_html = ""
    if risks:
        items = "".join(f"<li>⚠️ {r}</li>" for r in risks[:5])
        risks_html = f'<div class="card"><h3>⚠️ 주요 리스크</h3><ul>{items}</ul></div>'

    # ── 텔레그램 요약 ────────────────────────────
    tg = (data.get("telegram_summary") or "").replace("\n", "<br>")
    tg_html = (
        f'<div class="card"><h3>📱 텔레그램 요약</h3>'
        f'<div class="tg-box">{tg}</div></div>'
        if tg else ""
    )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>원자재 리포트 {today}</title>
<style>
  body {{ font-family:'Segoe UI',sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
  .wrap {{ max-width:980px; margin:0 auto; }}
  .card {{ background:#1e293b; border-radius:12px; padding:24px; margin-bottom:20px; border:1px solid #334155; }}
  h1 {{ margin:0 0 4px; font-size:1.6rem; }}
  h2 {{ color:#94a3b8; font-size:1rem; margin:0 0 16px; font-weight:400; }}
  h3 {{ color:#7dd3fc; border-bottom:1px solid #334155; padding-bottom:8px; margin-top:0; }}
  .badge {{ display:inline-block; padding:6px 16px; border-radius:999px; font-weight:700; font-size:1.1rem; color:#fff; background:{color}; margin-right:12px; }}
  .conf {{ color:#94a3b8; font-size:1rem; }}
  ul {{ margin:0; padding-left:20px; line-height:2; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.91rem; }}
  th,td {{ padding:8px 10px; border-bottom:1px solid #334155; }}
  tr:last-child td {{ border-bottom:none; }}
  .cat-label {{ color:#94a3b8; font-size:0.82rem; font-weight:600; text-transform:uppercase;
                letter-spacing:.05em; margin:16px 0 6px; padding-left:4px;
                border-left:3px solid #334155; }}
  .cat-label:first-child {{ margin-top:0; }}
  .tg-box {{ background:#0f172a; border-radius:8px; padding:16px; line-height:1.8; white-space:pre-wrap; }}
  .disclaimer {{ background:#1e293b; border:1px solid #334155; border-radius:8px;
                 padding:10px 16px; font-size:0.8rem; color:#64748b; margin-bottom:20px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>🛢️ 원자재 에이전트 리포트</h1>
    <h2>📅 {today} | DAILY</h2>
    <span class="badge">{sent.upper()}</span>
    <span class="conf">신뢰도 {conf*100:.0f}%</span>
  </div>
  <div class="disclaimer">본 리포트는 정보 제공 목적이며 투자 권유가 아닙니다.</div>
  {prices_html}
  <div class="card"><h3>📝 요약</h3><ul>{summary_html}</ul></div>
  {signals_html}
  {ideas_html}
  {risks_html}
  {tg_html}
</div>
</body>
</html>"""
