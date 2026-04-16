"""
layer1_agents/industrials/reporter/report_builder.py

산업재 에이전트 — 리포트 조립, HTML 생성, 텔레그램 포맷터

역할:
  - AgentReport + 원시 데이터 → JSON + HTML 파일 저장
  - 6개 테마 대시보드 HTML (종목별 수익률, 투자 아이디어, 섹터 분석)
  - 텔레그램 텍스트 메시지 포맷팅
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from shared.schema import AgentReport, KeySignal, Sentiment
from shared.utils import get_logger, today_str, save_report_json

from layer1_agents.industrials.config.industrials_config import THEMES

logger = get_logger("industrials.reporter.report_builder")


# ══════════════════════════════════════════════
# 1. 리포트 보강 (시장 수치 → key_signals 자동 추가)
# ══════════════════════════════════════════════

def enrich_report(
    report: AgentReport,
    raw_data: dict[str, Any],
    report_type: str,
) -> AgentReport:
    """Claude 분석 결과에 yfinance 수치 기반 key_signals를 앞에 삽입."""
    market = raw_data.get("market", {})
    auto_signals: list[KeySignal] = []

    for theme_id, theme_val in market.get("themes", {}).items():
        if not isinstance(theme_val, dict):
            continue
        summary = theme_val.get("summary", {})
        avg_chg = summary.get("avg_chg_1d_pct")
        if avg_chg is None:
            continue
        label = THEMES.get(theme_id, {}).get("label", theme_id)
        sig   = "high" if abs(avg_chg) >= 2.0 else "medium" if abs(avg_chg) >= 0.5 else "low"
        direction = "상승" if avg_chg > 0 else "하락" if avg_chg < 0 else "보합"
        auto_signals.append(KeySignal(
            name=f"{label} 섹터 평균",
            value=str(avg_chg),
            unit="%",
            change=f"{avg_chg:+.1f}%",
            significance=sig,
            description=(
                f"{label} 섹터 평균 {direction} {abs(avg_chg):.1f}%. "
                f"(상승 {summary.get('gainers_count',0)} / "
                f"하락 {summary.get('losers_count',0)}종목)"
            ),
        ))

    macro  = market.get("macro_indicators", {})
    copper = macro.get("HG=F")
    if copper and isinstance(copper, dict):
        chg = copper.get("chg_1d_pct", 0)
        auto_signals.append(KeySignal(
            name="구리 선물 (산업경기 선행지표)",
            value=str(copper.get("latest_close", "N/A")),
            unit="USD/lb",
            change=f"{chg:+.2f}%",
            significance="high" if abs(chg) >= 2.0 else "medium",
            description=f"구리 가격 {'상승' if chg > 0 else '하락'} — 산업재 원가·경기 선행 영향.",
        ))

    existing = {s.name for s in report.key_signals}
    report.key_signals = [s for s in auto_signals if s.name not in existing] + report.key_signals
    return report


# ══════════════════════════════════════════════
# 2. 파일 저장 (JSON + HTML)
# ══════════════════════════════════════════════

def save_report(
    report: AgentReport,
    raw_data: dict[str, Any],
    analysis_cache: dict,
) -> Path:
    """JSON 리포트 + HTML 대시보드 저장."""
    report_type = report.report_type.value
    out_path    = save_report_json("industrials", report_type, report.to_dict())
    logger.info(f"JSON 리포트 저장 → {out_path}")

    # 원시 요약 JSON
    try:
        raw_summary = _build_raw_summary(raw_data, analysis_cache)
        base_dir    = Path(out_path).parent
        (base_dir / "industrials_raw_summary.json").write_text(
            json.dumps(raw_summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        logger.debug(f"원시 데이터 저장 실패(무시): {e}")

    # HTML 대시보드
    html_path = save_html_report(report, raw_data, analysis_cache)
    if html_path:
        logger.info(f"HTML 리포트 저장 → {html_path}")

    return Path(out_path)


def save_html_report(
    report: AgentReport,
    raw_data: dict[str, Any],
    analysis_cache: dict,
) -> Optional[Path]:
    """HTML 대시보드 파일 생성 및 저장."""
    try:
        date     = raw_data.get("meta", {}).get("fetch_date", today_str())
        rtype    = report.report_type.value
        out_dir  = Path("outputs") / rtype / date
        out_dir.mkdir(parents=True, exist_ok=True)
        html_path = out_dir / "industrials_report.html"
        html_content = _build_html(report, raw_data, analysis_cache, date)
        html_path.write_text(html_content, encoding="utf-8")
        return html_path
    except Exception as e:
        logger.warning(f"HTML 생성 실패: {e}")
        return None


def _build_raw_summary(raw_data: dict, analysis_cache: dict) -> dict:
    market = raw_data.get("market", {})
    themes_summary: dict = {}
    for tid, tv in market.get("themes", {}).items():
        if not isinstance(tv, dict):
            continue
        s = tv.get("summary", {})
        themes_summary[tid] = {
            "label":       tv.get("label", ""),
            "avg_chg_1d":  s.get("avg_chg_1d_pct"),
            "top_gainers": s.get("top_gainers", [])[:3],
            "top_losers":  s.get("top_losers", [])[:3],
        }
    return {
        "fetch_date":      raw_data.get("meta", {}).get("fetch_date", ""),
        "themes_summary":  themes_summary,
        "news_count":      raw_data.get("news", {}).get("counts", {}),
        "macro":           {
            k: {"latest_close": v.get("latest_close"), "chg_1d_pct": v.get("chg_1d_pct")}
            for k, v in market.get("macro_indicators", {}).items()
            if isinstance(v, dict)
        },
        "theme_analysis":  analysis_cache.get("theme_analysis", {}),
        "trending_themes": analysis_cache.get("trending_themes", []),
    }


# ══════════════════════════════════════════════
# 3. HTML 대시보드 빌더
# ══════════════════════════════════════════════

_SENT_COLOR = {
    "bullish": "#22c55e",
    "bearish": "#ef4444",
    "neutral": "#94a3b8",
    "mixed":   "#f59e0b",
}
_THEME_EMOJI = {
    "defense":       "🔺",
    "shipbuilding":  "🚢",
    "aerospace":     "🚀",
    "machinery":     "⚙️",
    "steel":         "🏗️",
    "nuclear_energy": "☢️",
}
_DIR_COLOR = {
    "long":    "#22c55e",
    "short":   "#ef4444",
    "neutral": "#f59e0b",
}


def _build_html(
    report: AgentReport,
    raw_data: dict[str, Any],
    analysis_cache: dict,
    date: str,
) -> str:
    sent      = report.sentiment.value
    conf      = report.confidence
    color     = _SENT_COLOR.get(sent, "#94a3b8")
    market    = raw_data.get("market", {})
    extra     = report.raw_data or {}

    # ── 테마 카드 ──────────────────────────────
    theme_cards = _build_theme_cards(market)

    # ── 투자 아이디어 테이블 ────────────────────
    ideas_html = _build_ideas_table(report)

    # ── 핵심 시그널 ─────────────────────────────
    signals_html = _build_signals_table(report)

    # ── 시나리오 ────────────────────────────────
    scenario_html = _build_scenario(report)

    # ── 트렌딩 테마 ─────────────────────────────
    trending_html = _build_trending(extra)

    # ── 월간 구조적 트렌드 ──────────────────────
    structural_html = _build_structural(extra)

    # ── 테마별 분석 텍스트 (Claude 분석) ─────────
    theme_analysis_html = _build_theme_analysis(extra)

    # ── 뉴스 요약 ───────────────────────────────
    news_html = _build_news(raw_data)

    # ── 매크로 지표 ─────────────────────────────
    macro_html = _build_macro(market)

    # ── 요약 리스트 ─────────────────────────────
    summary_items = "".join(f"<li>{s}</li>" for s in report.summary)

    # ── 리스크 ──────────────────────────────────
    risk_items = "".join(f"<li>⚠️ {r}</li>" for r in report.risks[:5])

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>산업재 리포트 {date}</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{font-family:'Segoe UI',Apple SD Gothic Neo,sans-serif;background:#0f172a;color:#e2e8f0;padding:24px}}
  .wrap{{max-width:1200px;margin:0 auto}}
  .card{{background:#1e293b;border-radius:12px;padding:22px;margin-bottom:18px;border:1px solid #334155}}
  h1{{font-size:1.7rem;margin-bottom:4px}}
  h2{{color:#94a3b8;font-size:0.95rem;font-weight:400;margin-bottom:16px}}
  h3{{color:#7dd3fc;border-bottom:1px solid #334155;padding-bottom:8px;margin-bottom:14px;font-size:1.05rem}}
  .badge{{display:inline-block;padding:5px 14px;border-radius:999px;font-weight:700;color:#fff;background:{color};margin-right:10px}}
  .conf{{color:#94a3b8;font-size:0.95rem}}
  .grid-3{{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:16px;margin-bottom:18px}}
  .grid-2{{display:grid;grid-template-columns:repeat(auto-fit,minmax(500px,1fr));gap:16px;margin-bottom:18px}}
  .theme-card{{background:#1e293b;border-radius:10px;padding:18px;border:1px solid #334155}}
  .theme-header{{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}}
  .theme-label{{font-size:1rem;font-weight:700}}
  .theme-chg{{font-size:1.3rem;font-weight:800}}
  .up{{color:#22c55e}} .down{{color:#ef4444}} .flat{{color:#94a3b8}}
  .mover{{display:flex;justify-content:space-between;font-size:0.82rem;padding:3px 0;border-bottom:1px solid #0f172a}}
  .mover:last-child{{border-bottom:none}}
  .mover-name{{color:#cbd5e1;max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
  table{{width:100%;border-collapse:collapse;font-size:0.88rem}}
  th,td{{padding:8px 10px;border-bottom:1px solid #334155;text-align:left}}
  th{{color:#64748b;font-size:0.8rem;font-weight:600}}
  tr:last-child td{{border-bottom:none}}
  tr:hover td{{background:#243147}}
  ul{{padding-left:20px;line-height:2}}
  .disclaimer{{background:#1e293b;border:1px solid #334155;border-radius:8px;padding:10px 16px;font-size:0.78rem;color:#64748b;margin-bottom:18px}}
  .tg-box{{background:#0f172a;border-radius:8px;padding:16px;white-space:pre-wrap;line-height:1.8;font-size:0.9rem}}
  .scenario-grid{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px}}
  @media(max-width:700px){{.scenario-grid{{grid-template-columns:1fr}}}}
  .s-card{{background:#0f172a;border-radius:8px;padding:14px;border:1px solid #334155}}
  .s-title{{font-weight:700;margin-bottom:6px;font-size:0.9rem}}
  .s-text{{color:#94a3b8;font-size:0.83rem;line-height:1.6}}
  .trend-item{{background:#0f172a;border-radius:8px;padding:14px;margin-bottom:10px;border-left:3px solid #7dd3fc}}
  .trend-name{{font-weight:700;color:#7dd3fc;margin-bottom:4px}}
  .trend-thesis{{color:#94a3b8;font-size:0.85rem;line-height:1.6}}
  .theme-analysis-item{{background:#0f172a;border-radius:8px;padding:14px;margin-bottom:10px}}
  .ta-header{{display:flex;justify-content:space-between;margin-bottom:6px}}
  .ta-label{{font-weight:700;font-size:0.95rem}}
  .ta-trend{{font-size:0.82rem;padding:2px 8px;border-radius:4px;background:#334155}}
  .ta-signal{{color:#94a3b8;font-size:0.85rem;margin-bottom:4px}}
  .ta-korea{{color:#7dd3fc;font-size:0.82rem}}
  .news-item{{border-bottom:1px solid #334155;padding:8px 0}}
  .news-item:last-child{{border-bottom:none}}
  .news-title{{font-size:0.88rem;margin-bottom:2px}}
  .news-meta{{font-size:0.75rem;color:#64748b}}
</style>
</head>
<body>
<div class="wrap">

  <!-- 헤더 -->
  <div class="card">
    <h1>🏭 산업재 에이전트 리포트</h1>
    <h2>📅 {date} | {report.report_type.value.upper()} — 방산·조선·우주·기계·철강·원전</h2>
    <span class="badge">{sent.upper()}</span>
    <span class="conf">신뢰도 {conf*100:.0f}%  |  투자 아이디어 {len(report.investment_ideas)}개  |  시그널 {len(report.key_signals)}개</span>
  </div>

  <div class="disclaimer">본 리포트는 AI가 자동 생성한 정보 제공용 자료이며 투자 권유가 아닙니다. 실제 투자 결정은 반드시 본인 판단과 책임 하에 이루어져야 합니다.</div>

  <!-- 요약 -->
  <div class="card">
    <h3>📝 핵심 요약</h3>
    <ul>{summary_items}</ul>
  </div>

  <!-- 6개 테마 카드 -->
  <h3 style="color:#7dd3fc;padding:0 4px;margin-bottom:12px">📊 6대 테마 현황</h3>
  <div class="grid-3">{theme_cards}</div>

  <!-- 매크로 + 시그널 -->
  <div class="grid-2">
    {macro_html}
    {signals_html}
  </div>

  <!-- 테마별 Claude 분석 -->
  {theme_analysis_html}

  <!-- 투자 아이디어 -->
  {ideas_html}

  <!-- 트렌딩 테마 -->
  {trending_html}

  <!-- 구조적 트렌드 (월간) -->
  {structural_html}

  <!-- 시나리오 -->
  {scenario_html}

  <!-- 뉴스 -->
  {news_html}

  <!-- 리스크 -->
  <div class="card">
    <h3>⚠️ 주요 리스크</h3>
    <ul>{risk_items}</ul>
  </div>

  <!-- 텔레그램 요약 -->
  {"" if not report.telegram_summary else f'<div class="card"><h3>📱 텔레그램 요약</h3><div class="tg-box">{report.telegram_summary.replace(chr(10),"<br>")}</div></div>'}

</div>
</body>
</html>"""


# ── 섹션 빌더 함수들 ────────────────────────────────────────────


def _build_theme_cards(market: dict) -> str:
    """6개 테마 카드 HTML"""
    cards = ""
    for theme_id, theme_data in THEMES.items():
        label   = theme_data["label"]
        emoji   = _THEME_EMOJI.get(theme_id, "📌")
        tv      = market.get("themes", {}).get(theme_id, {})
        summary = tv.get("summary", {}) if isinstance(tv, dict) else {}
        avg_chg = summary.get("avg_chg_1d_pct")

        if avg_chg is not None:
            css  = "up" if avg_chg > 0 else "down" if avg_chg < 0 else "flat"
            arr  = "▲" if avg_chg > 0 else "▼" if avg_chg < 0 else "─"
            chg_str = f"{arr}{abs(avg_chg):.2f}%"
        else:
            css, chg_str = "flat", "N/A"

        # 상위 등락 종목
        movers_html = ""
        gainers = summary.get("top_gainers", [])[:2]
        losers  = summary.get("top_losers", [])[:2]
        for g in gainers:
            movers_html += (
                f'<div class="mover">'
                f'<span class="mover-name">▲ {g["name"]}({g["ticker"]})</span>'
                f'<span class="up">+{g["chg"]:.1f}%</span></div>'
            )
        for l in losers:
            movers_html += (
                f'<div class="mover">'
                f'<span class="mover-name">▼ {l["name"]}({l["ticker"]})</span>'
                f'<span class="down">{l["chg"]:.1f}%</span></div>'
            )

        desc = theme_data.get("description", "")[:60]
        cards += f"""<div class="theme-card">
  <div class="theme-header">
    <span class="theme-label">{emoji} {label}</span>
    <span class="theme-chg {css}">{chg_str}</span>
  </div>
  <div style="color:#64748b;font-size:0.78rem;margin-bottom:8px">{desc}</div>
  {movers_html if movers_html else '<div style="color:#475569;font-size:0.8rem">데이터 수집 중...</div>'}
</div>"""
    return cards


def _build_ideas_table(report: AgentReport) -> str:
    if not report.investment_ideas:
        return ""
    rows = ""
    for idea in report.investment_ideas:
        dc = _DIR_COLOR.get(idea.direction, "#f59e0b")
        rows += f"""<tr>
  <td><strong>{idea.ticker}</strong></td>
  <td>{idea.name}</td>
  <td style="color:{dc};font-weight:700;text-align:center">{idea.direction.upper()}</td>
  <td style="font-size:0.83rem;color:#94a3b8">{idea.rationale[:100]}</td>
  <td style="text-align:center;color:#7dd3fc">{idea.time_horizon}</td>
</tr>"""
    return f"""<div class="card">
  <h3>💡 투자 아이디어 ({len(report.investment_ideas)}개)</h3>
  <table>
    <thead><tr><th>티커</th><th>종목명</th><th style="text-align:center">방향</th><th>투자 근거</th><th style="text-align:center">기간</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""


def _build_signals_table(report: AgentReport) -> str:
    if not report.key_signals:
        return ""
    rows = ""
    for sig in report.key_signals[:10]:
        sc = {"high": "#ef4444", "medium": "#f59e0b", "low": "#22c55e"}.get(sig.significance, "#94a3b8")
        rows += f"""<tr>
  <td><strong>{sig.name}</strong></td>
  <td style="text-align:center">{sig.value}{sig.unit}</td>
  <td style="color:{sc};text-align:center">{sig.change}</td>
  <td style="font-size:0.8rem;color:#94a3b8">{sig.description[:80]}</td>
</tr>"""
    return f"""<div class="card">
  <h3>📡 핵심 시그널</h3>
  <table>
    <thead><tr><th>지표</th><th style="text-align:center">값</th><th style="text-align:center">변화</th><th>해석</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""


def _build_scenario(report: AgentReport) -> str:
    mo = report.market_outlook
    if not (mo.base or mo.bull or mo.bear):
        return ""
    return f"""<div class="card">
  <h3>🔭 시나리오 분석</h3>
  <div class="scenario-grid">
    <div class="s-card"><div class="s-title" style="color:#f59e0b">🟡 기본 시나리오</div><div class="s-text">{mo.base}</div></div>
    <div class="s-card"><div class="s-title" style="color:#22c55e">🟢 강세 시나리오</div><div class="s-text">{mo.bull}</div></div>
    <div class="s-card"><div class="s-title" style="color:#ef4444">🔴 약세 시나리오</div><div class="s-text">{mo.bear}</div></div>
  </div>
</div>"""


def _build_trending(extra: dict) -> str:
    trends = extra.get("trending_themes", [])
    if not trends:
        return ""
    items = ""
    momentum_color = {
        "급등": "#22c55e", "상승": "#4ade80",
        "횡보": "#94a3b8",
        "하락": "#f87171", "급락": "#ef4444",
    }
    for t in trends:
        mc = momentum_color.get(t.get("momentum", ""), "#94a3b8")
        items += f"""<div class="trend-item">
  <div class="trend-name">{t.get('theme','')}
    <span style="color:{mc};font-size:0.8rem;margin-left:8px">{t.get('momentum','')}</span>
  </div>
  <div class="trend-thesis">{t.get('reason','')}</div>
  {"" if not t.get('investment_approach') else f'<div style="color:#7dd3fc;font-size:0.82rem;margin-top:6px">💡 {t["investment_approach"]}</div>'}
</div>"""
    return f'<div class="card"><h3>🔥 트렌딩 테마</h3>{items}</div>'


def _build_structural(extra: dict) -> str:
    trends = extra.get("structural_trends", [])
    if not trends:
        return ""
    items = ""
    for t in trends:
        kr = ", ".join(t.get("key_beneficiaries_kr", []))
        gl = ", ".join(t.get("key_beneficiaries_global", []))
        items += f"""<div class="trend-item">
  <div class="trend-name">📈 {t.get('trend_name','')}</div>
  <div class="trend-thesis">{t.get('description','')}</div>
  {"" if not t.get('investment_thesis') else f'<div style="color:#fbbf24;font-size:0.82rem;margin-top:6px">💡 {t["investment_thesis"]}</div>'}
  {"" if not kr else f'<div style="margin-top:6px;font-size:0.8rem"><span style="color:#64748b">국내 수혜:</span> <span style="color:#7dd3fc">{kr}</span></div>'}
  {"" if not gl else f'<div style="font-size:0.8rem"><span style="color:#64748b">글로벌:</span> <span style="color:#94a3b8">{gl}</span></div>'}
</div>"""
    return f'<div class="card"><h3>🏗️ 구조적 장기 트렌드 (월간 분석)</h3>{items}</div>'


def _build_theme_analysis(extra: dict) -> str:
    ta = extra.get("theme_analysis", {})
    if not ta:
        return ""
    LABELS = {
        "defense": "🔺 방산", "shipbuilding": "🚢 조선",
        "aerospace": "🚀 우주·항공", "machinery": "⚙️ 산업기계",
        "steel": "🏗️ 철강·소재", "nuclear_energy": "☢️ 원전·에너지인프라",
    }
    TREND_COLOR = {
        "상승": "#22c55e", "급등": "#22c55e",
        "하락": "#ef4444", "급락": "#ef4444",
        "횡보": "#94a3b8", "혼조": "#f59e0b",
    }
    items = ""
    for tid, analysis in ta.items():
        if not isinstance(analysis, dict):
            continue
        label = LABELS.get(tid, tid)
        trend = analysis.get("trend", "")
        tc    = TREND_COLOR.get(trend, "#94a3b8")
        items += f"""<div class="theme-analysis-item">
  <div class="ta-header">
    <span class="ta-label">{label}</span>
    <span class="ta-trend" style="color:{tc}">{trend}</span>
  </div>
  {"" if not analysis.get('signal') else f'<div class="ta-signal">📡 {analysis["signal"]}</div>'}
  {"" if not analysis.get('key_event') else f'<div style="color:#fbbf24;font-size:0.82rem;margin-bottom:4px">🔔 {analysis["key_event"]}</div>'}
  {"" if not analysis.get('korea_angle') else f'<div class="ta-korea">🇰🇷 {analysis["korea_angle"]}</div>'}
</div>"""
    if not items:
        return ""
    return f'<div class="card"><h3>🔍 테마별 세부 분석 (Claude)</h3>{items}</div>'


def _build_news(raw_data: dict) -> str:
    news    = raw_data.get("news", {})
    by_theme = news.get("by_theme", {})
    LABELS  = {
        "defense": "🔺 방산", "shipbuilding": "🚢 조선",
        "aerospace": "🚀 우주", "machinery": "⚙️ 기계",
        "steel": "🏗️ 철강", "nuclear_energy": "☢️ 원전",
    }
    sections = ""
    for tid, arts in by_theme.items():
        if not arts:
            continue
        label = LABELS.get(tid, tid)
        items = ""
        for a in arts[:5]:
            pub = a.get("published", "")[:10]
            url = a.get("url", "#")
            items += f"""<div class="news-item">
  <div class="news-title"><a href="{url}" style="color:#e2e8f0;text-decoration:none" target="_blank">{a['title']}</a></div>
  <div class="news-meta">{pub} · {a.get('source','')}</div>
</div>"""
        sections += f'<div style="margin-bottom:16px"><div style="color:#7dd3fc;font-weight:600;margin-bottom:6px">{label}</div>{items}</div>'

    if not sections:
        return ""
    total = news.get("counts", {}).get("total", 0)
    return f'<div class="card"><h3>📰 테마별 뉴스 ({total}건 수집)</h3>{sections}</div>'


def _build_macro(market: dict) -> str:
    macro = market.get("macro_indicators", {})
    if not macro:
        return ""
    MACRO_LABELS = {
        "HG=F": "구리 (산업경기)",
        "CL=F": "WTI 원유",
        "^TNX": "미국 10년금리",
        "^KS11": "KOSPI",
        "^GSPC": "S&P500",
        "DJI":  "다우존스",
    }
    rows = ""
    for ticker, label in MACRO_LABELS.items():
        d = macro.get(ticker)
        if not d or not isinstance(d, dict):
            continue
        close = d.get("latest_close", "N/A")
        chg   = d.get("chg_1d_pct", 0)
        cc    = "#22c55e" if chg > 0 else "#ef4444" if chg < 0 else "#94a3b8"
        rows += f"""<tr>
  <td>{label}</td>
  <td style="text-align:right">{close}</td>
  <td style="text-align:right;color:{cc};font-weight:600">{chg:+.2f}%</td>
</tr>"""
    if not rows:
        return ""
    return f"""<div class="card">
  <h3>🌐 매크로 지표</h3>
  <table>
    <thead><tr><th>지표</th><th style="text-align:right">현재</th><th style="text-align:right">변화</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""


# ══════════════════════════════════════════════
# 4. 텔레그램 포맷터
# ══════════════════════════════════════════════

class IndustrialsTelegramFormatter:
    """산업재 리포트 텔레그램 메시지 생성"""

    THEME_EMOJI = _THEME_EMOJI

    def format(self, report: AgentReport, raw_data: dict, report_type: str = "daily") -> str:
        if report.telegram_summary:
            return self._enrich_tg_summary(report, raw_data)
        if report_type == "daily":
            return self._build_daily(report, raw_data)
        elif report_type == "weekly":
            return self._build_weekly(report, raw_data)
        else:
            return self._build_monthly(report, raw_data)

    def _enrich_tg_summary(self, report: AgentReport, raw_data: dict) -> str:
        base   = report.telegram_summary
        market = raw_data.get("market", {})
        for theme_id, theme_val in market.get("themes", {}).items():
            summary = theme_val.get("summary", {}) if isinstance(theme_val, dict) else {}
            avg_chg = summary.get("avg_chg_1d_pct")
            if avg_chg is not None:
                label = THEMES.get(theme_id, {}).get("label", "")
                base = base.replace(
                    f"{self.THEME_EMOJI.get(theme_id,'')}{label}: [동향]",
                    f"{self.THEME_EMOJI.get(theme_id,'')}{label}: {avg_chg:+.1f}%",
                )
        return base

    def _build_daily(self, report: AgentReport, raw_data: dict) -> str:
        date = raw_data.get("meta", {}).get("fetch_date", today_str())
        sent = {"bullish": "📈", "bearish": "📉", "neutral": "➡️", "mixed": "🔀"}.get(
            report.sentiment.value, "➡️"
        )
        conf = int(report.confidence * 100)
        lines = [f"🏭 산업재 일간 리포트 {date} {sent}({conf}%)\n"]
        for s in report.summary[:2]:
            lines.append(f"• {s}")
        lines.append("")
        market = raw_data.get("market", {})
        lines.append("테마별 등락")
        for tid, emoji in self.THEME_EMOJI.items():
            tv      = market.get("themes", {}).get(tid, {})
            summary = tv.get("summary", {}) if isinstance(tv, dict) else {}
            chg     = summary.get("avg_chg_1d_pct")
            label   = THEMES.get(tid, {}).get("label", tid)
            if chg is not None:
                arr = "▲" if chg > 0 else "▼" if chg < 0 else "─"
                lines.append(f"{emoji}{label}: {arr}{abs(chg):.1f}%")
        lines.append("")
        if report.investment_ideas:
            lines.append("💡 오늘의 주목 종목")
            for idea in report.investment_ideas[:2]:
                de = "🔺" if idea.direction == "long" else "🔻" if idea.direction == "short" else "➡️"
                lines.append(f"{de} {idea.name}({idea.ticker})")
                lines.append(f"   {idea.rationale[:100]}")
        lines.append("")
        if report.risks:
            lines.append(f"⚠️ {report.risks[0][:80]}")
        return "\n".join(lines)

    def _build_weekly(self, report: AgentReport, raw_data: dict) -> str:
        lines = [f"🏭 산업재 주간 리포트 {report.period}\n"]
        for s in report.summary:
            lines.append(f"• {s}")
        lines.append("")
        if report.investment_ideas:
            lines.append("💡 주간 Top Picks")
            for idea in report.investment_ideas[:3]:
                lines.append(f"• {idea.name}({idea.ticker}) — {idea.rationale[:80]}")
        return "\n".join(lines)

    def _build_monthly(self, report: AgentReport, raw_data: dict) -> str:
        lines = [f"🏭 산업재 월간 리포트 {report.period}\n"]
        for s in report.summary:
            lines.append(f"• {s}")
        lines.append("")
        extra = report.raw_data or {}
        for t in extra.get("structural_trends", [])[:3]:
            lines.append(f"📈 {t.get('trend_name','')} — {t.get('investment_thesis','')[:80]}")
        return "\n".join(lines)
