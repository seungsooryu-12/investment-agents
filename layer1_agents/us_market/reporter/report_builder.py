"""
layer1_agents/us_market/reporter/report_builder.py
Claude 분석 결과 → AgentReport 변환 + HTML 리포트 저장

변경 이력:
  v2 — 주요지수 5d/20d/1y, Mag7 20d/1y, 섹터 20d/1y 추가;
        FRED 지표 설명 + 파생효과 카드;
        시가총액 TOP20 (Mag7 제외) 테이블 추가
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from shared.schema import (
    AgentReport, KeySignal, InvestmentIdea, MarketOutlook,
    ReportType, Sentiment,
)
from shared.utils import save_report_json, today_str, now_iso, period_label

logger = logging.getLogger("agent.us_market.reporter")

SENTIMENT_MAP = {
    "bullish":         Sentiment.BULLISH,
    "neutral_bullish": Sentiment.BULLISH,
    "neutral":         Sentiment.NEUTRAL,
    "neutral_bearish": Sentiment.BEARISH,
    "bearish":         Sentiment.BEARISH,
    "mixed":           Sentiment.MIXED,
}

MARKET_PHASE_EMOJI = {
    "bull_run":      "🐂",
    "correction":    "📉",
    "consolidation": "↔️",
    "bear_market":   "🐻",
    "recovery":      "🌱",
    "unknown":       "❓",
}

# ──────────────────────────────────────────────
# FRED 지표 메타 (설명 + 파생효과)
# ──────────────────────────────────────────────
FRED_META: dict[str, dict] = {
    "fedfunds": {
        "label": "연방기금금리",
        "desc":  "Fed가 설정하는 단기 기준금리. 미국 통화정책의 핵심 레버.",
        "effect": "↑ 인상 → 대출비용 상승, 성장주 할인율 증가, 달러 강세, 채권 매력도 상승. "
                  "↓ 인하 → 유동성 확대, PER 확장 가능, 위험자산 선호 증가.",
        "icon": "🏦",
    },
    "t10y2y": {
        "label": "10Y-2Y 스프레드",
        "desc":  "장기(10년) vs 단기(2년) 국채 금리 차이. 수익률 곡선 기울기.",
        "effect": "양수(정상) → 경기 확장 기대. "
                  "음수(역전) → 역사적으로 12~18개월 내 경기침체 선행 지표. "
                  "S&P500 평균 고점 이후 -20%+ 하락 패턴과 연관.",
        "icon": "📐",
    },
    "real10y": {
        "label": "실질 10년 금리 (TIPS)",
        "desc":  "인플레이션을 제거한 실질 장기 금리 (TIPS 기반).",
        "effect": "↑ 상승 → 주식 할인율 직접 상승 → 고PER 성장주(기술주) 밸류에이션 압박. "
                  "↓ 하락(마이너스) → 주식 상대 매력 상승, 금 강세.",
        "icon": "📊",
    },
    "hy_oas": {
        "label": "HY 크레딧 스프레드 (OAS)",
        "desc":  "하이일드(투기등급) 채권과 국채의 금리 차이(bps). 기업 신용리스크 온도계.",
        "effect": "300bps 이하 → 신용환경 양호, 위험선호. "
                  "400~600bps → 신용 긴장, 경기 우려. "
                  "600bps+ → 신용위기 수준 → 주식 급락, 유동성 경색 동반 가능.",
        "icon": "📉",
    },
    "ig_oas": {
        "label": "IG 크레딧 스프레드 (OAS)",
        "desc":  "투자등급 회사채와 국채의 금리 차이(bps). HY보다 선행 안정 지표.",
        "effect": "↑ 확대 → 우량기업도 신용 우려 → 경기 하강 초기 신호. "
                  "↓ 축소 → 신용시장 안정 → 주식 랠리 지속 가능성 증가.",
        "icon": "🏢",
    },
    "t10y3m": {
        "label": "10Y-3M 스프레드",
        "desc":  "Fed 연구에서 경기침체 예측력 가장 높은 스프레드(Estrella & Mishkin).",
        "effect": "역전(-) 시 6~12개월 내 경기침체 확률 급등 (역사적 80%+ 정확도). "
                  "현재 역전 심화 중이면 방어적 포트폴리오 전환 시그널.",
        "icon": "⏱️",
    },
    "m2": {
        "label": "M2 통화량",
        "desc":  "현금+요구불예금+저축성예금 등 광의 통화 공급량 (십억 달러).",
        "effect": "↑ 증가 → 시중 유동성 풍부 → 자산가격 상승 압력, 인플레 위험. "
                  "↓ 감소(YoY -) → 역사적 희귀 현상 → 긴축 과잉 우려, 자산시장 조정 선행.",
        "icon": "💵",
    },
}


# ──────────────────────────────────────────────
# AgentReport 빌더
# ──────────────────────────────────────────────

def build_report(
    analysis: dict[str, Any],
    raw_data: dict,
    report_type: str = "daily",
) -> AgentReport:
    """Claude 분석 결과를 AgentReport로 변환한다."""
    summary    = analysis.get("summary", ["미국 주식시장 분석"])[:3]
    sentiment  = SENTIMENT_MAP.get(analysis.get("sentiment", "neutral"), Sentiment.NEUTRAL)
    confidence = float(analysis.get("confidence", 0.5))

    # ── 핵심 시그널 ──
    signals: list[KeySignal] = []

    for alert in (raw_data.get("all_alerts", []) or [])[:4]:
        signals.append(KeySignal(name=alert[:60], significance="high", description=alert))

    indices = (raw_data.get("yfinance", {}).get("snapshot", {}).get("indices", []) or [])
    for idx in indices[:3]:
        cp   = idx.get("change_pct", 0)
        t20  = idx.get("trend_20d", 0)
        t1y  = idx.get("trend_1y", 0)
        signals.append(KeySignal(
            name=f"{idx.get('name','')} {cp:+.2f}%",
            value=idx.get("close"),
            unit="pt",
            change=f"1일{cp:+.2f}% / 20일{t20:+.2f}% / 1년{t1y:+.2f}%",
            significance="high" if idx.get("is_large_move") else "medium",
            description=f"종가 {idx.get('close',0):,.2f}",
        ))

    vix_level  = raw_data.get("vix_level", 0.0)
    vix_regime = raw_data.get("vix_regime", "unknown")
    if vix_level:
        signals.append(KeySignal(
            name=f"VIX {vix_level:.1f} ({vix_regime.upper()})",
            value=round(vix_level, 2),
            unit="pts",
            significance="high" if vix_level >= 25 else "medium",
            description=analysis.get("vix_analysis", ""),
        ))

    hy_oas = (raw_data.get("fred", {}).get("latest", {}) or {}).get("hy_oas")
    if hy_oas:
        signals.append(KeySignal(
            name=f"HY 크레딧 스프레드 {hy_oas:.0f}bps",
            value=round(hy_oas, 1),
            unit="bps",
            significance="high" if hy_oas >= 400 else "medium",
            description=analysis.get("credit_analysis", ""),
        ))

    # ── 투자 아이디어 ──
    ideas: list[InvestmentIdea] = []
    for item in (analysis.get("investment_implications", []) or [])[:5]:
        ideas.append(InvestmentIdea(
            ticker=item.get("instrument", ""),
            direction=item.get("direction", "neutral"),
            rationale=item.get("rationale", ""),
            time_horizon=item.get("timeframe", "1W"),
        ))

    # ── 리스크 ──
    risks_raw = analysis.get("key_risks", []) or []
    risks = [r.get("risk", str(r)) if isinstance(r, dict) else str(r) for r in risks_raw]

    # ── 시장 전망 ──
    phase       = analysis.get("market_phase", "unknown")
    phase_emoji = MARKET_PHASE_EMOJI.get(phase, "")
    sr          = analysis.get("sector_rotation", {}) or {}
    outlook = MarketOutlook(
        base=f"{phase_emoji} {phase.replace('_', ' ').title()} — {analysis.get('market_phase_reason', '')}",
        bull=" / ".join(sr.get("top_sectors", [])[:2]) + " 섹터 주도",
        bear=" / ".join(sr.get("bottom_sectors", [])[:2]) + " 섹터 약세 확산",
    )

    report = AgentReport(
        agent_id="us_market",
        report_type=ReportType(report_type),
        timestamp=now_iso(),
        period=today_str() if report_type == "daily" else period_label(report_type),
        summary=summary,
        sentiment=sentiment,
        confidence=confidence,
        key_signals=signals,
        market_outlook=outlook,
        investment_ideas=ideas,
        risks=risks,
        telegram_summary=analysis.get("telegram_summary", ""),
        raw_data_refs=["yfinance:SPY", "yfinance:QQQ", "yfinance:^VIX",
                       "FRED:BAMLH0A0HYM2", "FRED:T10Y2Y"],
    )
    return report


def save_report(
    report: AgentReport,
    raw_data: Optional[dict] = None,
    report_type: str = "daily",
) -> Optional[str]:
    try:
        report_dict = report.to_dict()
        if raw_data:
            report_dict["market_snapshot"] = _build_market_table(raw_data)

        path = save_report_json("us_market", report_type, report_dict)
        logger.info(f"US Market 리포트 저장: {path}")

        html_path = _save_html_report(report_dict, raw_data or {}, report_type)
        if html_path:
            logger.info(f"HTML 리포트 저장: {html_path}")

        return str(path)
    except Exception as e:
        logger.error(f"US Market 리포트 저장 실패: {e}")
        return None


# ──────────────────────────────────────────────
# 내부 유틸
# ──────────────────────────────────────────────

def _build_market_table(raw_data: dict) -> dict:
    snapshot    = raw_data.get("yfinance", {}).get("snapshot", {})
    fred_latest = raw_data.get("fred", {}).get("latest", {}) or {}
    return {
        "indices":        _clean_list(snapshot.get("indices", [])),
        "sectors":        _clean_list(snapshot.get("sectors", [])),
        "mag7":           _clean_list(snapshot.get("mag7", [])),
        "top20":          _clean_list(snapshot.get("top20", [])),
        "vix_level":      raw_data.get("vix_level", 0.0),
        "vix_regime":     raw_data.get("vix_regime", ""),
        "sector_rotation": snapshot.get("sector_rotation", {}),
        "fred": {
            "fedfunds": fred_latest.get("fedfunds"),
            "t10y2y":   fred_latest.get("t10y2y"),
            "t10y3m":   fred_latest.get("t10y3m"),
            "real10y":  fred_latest.get("real10y"),
            "hy_oas":   fred_latest.get("hy_oas"),
            "ig_oas":   fred_latest.get("ig_oas"),
            "m2":       fred_latest.get("m2"),
        },
    }


def _clean_list(items: list) -> list[dict]:
    result = []
    for item in items:
        clean = {}
        for k, v in item.items():
            if v is None:
                clean[k] = None
            else:
                try:
                    clean[k] = float(v) if isinstance(v, (int, float)) else v
                except (TypeError, ValueError):
                    clean[k] = v
        result.append(clean)
    return result


def _color_class(val: Optional[float]) -> str:
    if val is None:
        return "flat"
    return "up" if val > 0 else ("dn" if val < 0 else "flat")


def _fmt_pct(val: Optional[float]) -> str:
    return f"{val:+.2f}%" if val is not None else "-"


# ──────────────────────────────────────────────
# HTML 빌더 헬퍼
# ──────────────────────────────────────────────

def _trend_cell(val: Optional[float]) -> str:
    """색상 적용된 추세 td 태그 문자열"""
    css = _color_class(val)
    return f'<td class="{css}" style="text-align:right">{_fmt_pct(val)}</td>'


def _build_indices_table(tickers: list[dict]) -> str:
    """주요 지수: 종가 / 1일 / 5일 / 20일 / 1년"""
    if not tickers:
        return ""
    rows = ""
    for t in tickers:
        cp    = t.get("change_pct")
        name  = t.get("name", "")
        sym   = t.get("symbol", "")
        close = t.get("close", 0)
        rows += f"""<tr>
  <td><strong>{name}</strong><br><small style="color:#64748b">{sym}</small></td>
  <td style="text-align:right">{close:,.2f}</td>
  {_trend_cell(cp)}
  {_trend_cell(t.get('trend_5d'))}
  {_trend_cell(t.get('trend_20d'))}
  {_trend_cell(t.get('trend_1y'))}
</tr>"""
    return f"""<div class="card">
  <h3>📊 주요 지수</h3>
  <table>
    <thead><tr>
      <th>지수</th>
      <th style="text-align:right">종가</th>
      <th style="text-align:right">1일</th>
      <th style="text-align:right">5일</th>
      <th style="text-align:right">20일</th>
      <th style="text-align:right">1년</th>
    </tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""


def _build_mag7_table(tickers: list[dict], title: str = "💎 매그니피센트 7") -> str:
    """Mag7 / TOP20: 종가 / 1일 / 20일 / 1년"""
    if not tickers:
        return ""
    rows = ""
    for t in tickers:
        cp    = t.get("change_pct")
        name  = t.get("name", "")
        sym   = t.get("symbol", "")
        close = t.get("close", 0)
        rows += f"""<tr>
  <td><strong>{name}</strong><br><small style="color:#64748b">{sym}</small></td>
  <td style="text-align:right">${close:,.2f}</td>
  {_trend_cell(cp)}
  {_trend_cell(t.get('trend_20d'))}
  {_trend_cell(t.get('trend_1y'))}
</tr>"""
    return f"""<div class="card">
  <h3>{title}</h3>
  <table>
    <thead><tr>
      <th>종목</th>
      <th style="text-align:right">종가</th>
      <th style="text-align:right">1일</th>
      <th style="text-align:right">20일</th>
      <th style="text-align:right">1년</th>
    </tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""


def _build_sector_table(sectors: list[dict], rotation: dict) -> str:
    """섹터 로테이션: 1일 / 5일 / 20일 / 1년 + 방향 바"""
    if not sectors:
        return ""
    signal = rotation.get("signal", "neutral")
    signal_label = {"offensive": "⚔️ 공격적", "defensive": "🛡️ 방어적", "neutral": "↔️ 중립"}.get(signal, "")
    rows = ""
    for s in sectors:
        cp         = s.get("change_pct") or 0
        bar_color  = "#22c55e" if cp > 0 else "#ef4444"
        bar_width  = min(abs(cp) * 15, 80)
        rows += f"""<tr>
  <td>{s.get('name','')}<br><small style="color:#64748b">{s.get('symbol','')}</small></td>
  <td style="text-align:right">
    <span style="display:inline-block;width:{bar_width}px;height:6px;background:{bar_color};border-radius:3px;vertical-align:middle;margin-right:4px"></span>
    <span class="{_color_class(cp)}">{_fmt_pct(cp)}</span>
  </td>
  {_trend_cell(s.get('trend_5d'))}
  {_trend_cell(s.get('trend_20d'))}
  {_trend_cell(s.get('trend_1y'))}
</tr>"""
    return f"""<div class="card">
  <h3>🔄 섹터 로테이션 <small style="font-size:0.85rem;color:#94a3b8;font-weight:400">— {signal_label}</small></h3>
  <table>
    <thead><tr>
      <th>섹터</th>
      <th style="text-align:right">1일</th>
      <th style="text-align:right">5일</th>
      <th style="text-align:right">20일</th>
      <th style="text-align:right">1년</th>
    </tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>"""


def _build_fred_card(fred: dict) -> str:
    """FRED 지표 — 값 + 설명 + 파생효과 카드"""

    def _color_fred(key: str, val: Optional[float]) -> str:
        if val is None:
            return "#94a3b8"
        if key in ("hy_oas",):
            return "#ef4444" if val > 400 else ("#f59e0b" if val > 250 else "#22c55e")
        if key in ("ig_oas",):
            return "#ef4444" if val > 150 else ("#f59e0b" if val > 100 else "#22c55e")
        if key in ("t10y2y", "t10y3m"):
            return "#ef4444" if val < 0 else ("#f59e0b" if val < 0.5 else "#22c55e")
        if key == "real10y":
            return "#ef4444" if val > 2.5 else ("#f59e0b" if val > 1.5 else "#22c55e")
        return "#e2e8f0"

    cards_html = ""
    keys_order = ["fedfunds", "t10y2y", "real10y", "hy_oas", "ig_oas", "t10y3m", "m2"]
    suffix_map = {
        "fedfunds": "%", "t10y2y": "%", "t10y3m": "%",
        "real10y": "%", "hy_oas": "bps", "ig_oas": "bps", "m2": "Bn",
    }

    for key in keys_order:
        meta  = FRED_META.get(key, {})
        val   = fred.get(key)
        sfx   = suffix_map.get(key, "")
        fmt   = f"{val:.2f}{sfx}" if val is not None else "N/A"
        color = _color_fred(key, val)
        label = meta.get("label", key)
        desc  = meta.get("desc", "")
        effect = meta.get("effect", "")
        icon  = meta.get("icon", "📌")

        cards_html += f"""
<div class="fred-item">
  <div class="fred-header">
    <span class="fred-icon">{icon}</span>
    <div>
      <div class="fred-label">{label}</div>
      <div class="fred-val" style="color:{color}">{fmt}</div>
    </div>
  </div>
  <div class="fred-desc">{desc}</div>
  <div class="fred-effect">💡 {effect}</div>
</div>"""

    return f"""<div class="card">
  <h3>📐 FRED 시장 맥락 지표</h3>
  <div class="fred-grid">{cards_html}</div>
</div>"""


# ──────────────────────────────────────────────
# HTML 저장
# ──────────────────────────────────────────────

def _save_html_report(
    report_dict: dict,
    raw_data: dict,
    report_type: str,
) -> Optional[Path]:
    try:
        today     = today_str()
        html_dir  = Path("outputs") / report_type / today
        html_dir.mkdir(parents=True, exist_ok=True)
        html_path = html_dir / "us_market_report.html"
        html_path.write_text(
            _build_html(report_dict, raw_data, today, report_type),
            encoding="utf-8",
        )
        return html_path
    except Exception as e:
        logger.warning(f"HTML 생성 실패: {e}")
        return None


def _build_html(data: dict, raw_data: dict, today: str, report_type: str) -> str:
    SENT_COLOR = {
        "bullish": "#22c55e", "bearish": "#ef4444",
        "neutral": "#94a3b8", "mixed":   "#f59e0b",
    }
    REGIME_COLOR = {
        "low":      "#22c55e", "normal":   "#94a3b8",
        "elevated": "#f59e0b", "fear":     "#f97316",
        "panic":    "#ef4444", "unknown":  "#94a3b8",
    }

    sent       = data.get("sentiment", "neutral")
    conf       = data.get("confidence", 0)
    color      = SENT_COLOR.get(sent, "#94a3b8")
    ms         = data.get("market_snapshot", {})
    vix_level  = ms.get("vix_level", 0) or raw_data.get("vix_level", 0)
    vix_regime = ms.get("vix_regime", "") or raw_data.get("vix_regime", "")
    vix_color  = REGIME_COLOR.get(vix_regime, "#94a3b8")

    indices_html  = _build_indices_table(ms.get("indices", []))
    sectors_html  = _build_sector_table(ms.get("sectors", []), ms.get("sector_rotation", {}))
    mag7_html     = _build_mag7_table(ms.get("mag7", []),  "💎 매그니피센트 7")
    top20_html    = _build_mag7_table(ms.get("top20", []), "🏆 시가총액 TOP 20 (Mag7 제외)")
    fred_html     = _build_fred_card(ms.get("fred", {}) or {})

    summary_html = "".join(f"<li>{s}</li>" for s in data.get("summary", []))

    alerts = raw_data.get("all_alerts", []) or []
    alerts_html = ""
    if alerts:
        items = "".join(f"<li>{a}</li>" for a in alerts)
        alerts_html = f'<div class="card"><h3>⚠️ 주요 시그널</h3><ul>{items}</ul></div>'

    tg = data.get("telegram_summary", "").replace("\n", "<br>")

    css = f"""
body {{ font-family:'Segoe UI',sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
.wrap {{ max-width:1200px; margin:0 auto; }}
.card {{ background:#1e293b; border-radius:12px; padding:24px; margin-bottom:20px; border:1px solid #334155; }}
.grid2 {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
h1 {{ margin:0 0 4px; font-size:1.6rem; }}
h2 {{ color:#94a3b8; font-size:1rem; margin:0 0 16px; font-weight:400; }}
h3 {{ color:#7dd3fc; border-bottom:1px solid #334155; padding-bottom:8px; margin-top:0; }}
.badge {{ display:inline-block; padding:6px 16px; border-radius:999px; font-weight:700; font-size:1.1rem; color:#fff; background:{color}; margin-right:12px; }}
.vix-badge {{ display:inline-block; padding:4px 12px; border-radius:999px; font-weight:600; color:#fff; background:{vix_color}; margin-right:8px; }}
.conf {{ color:#94a3b8; }}
ul {{ margin:0; padding-left:20px; line-height:1.9; }}
table {{ width:100%; border-collapse:collapse; font-size:0.88rem; }}
th {{ color:#64748b; font-size:0.80rem; padding:8px 10px; border-bottom:1px solid #334155; text-align:left; }}
td {{ padding:8px 10px; border-bottom:1px solid #1e293b; }}
tr:last-child td {{ border-bottom:none; }}
.up {{ color:#22c55e; font-weight:600; }}
.dn {{ color:#ef4444; font-weight:600; }}
.flat {{ color:#94a3b8; }}
.tg-box {{ background:#0f172a; border-radius:8px; padding:16px; line-height:1.8; white-space:pre-wrap; }}
.disclaimer {{ background:#1e293b; border:1px solid #334155; border-radius:8px; padding:10px 16px; font-size:0.8rem; color:#64748b; margin-bottom:20px; }}
/* FRED 카드 */
.fred-grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(320px,1fr)); gap:14px; }}
.fred-item {{ background:#0f172a; border-radius:10px; padding:14px 16px; border:1px solid #334155; }}
.fred-header {{ display:flex; align-items:center; gap:10px; margin-bottom:8px; }}
.fred-icon {{ font-size:1.4rem; }}
.fred-label {{ font-size:0.78rem; color:#94a3b8; }}
.fred-val {{ font-size:1.5rem; font-weight:700; }}
.fred-desc {{ font-size:0.82rem; color:#cbd5e1; line-height:1.5; margin-bottom:6px; }}
.fred-effect {{ font-size:0.80rem; color:#7dd3fc; line-height:1.5; border-left:2px solid #334155; padding-left:8px; }}
"""

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>🇺🇸 미국 주식시장 리포트 {today}</title>
<style>{css}</style>
</head>
<body>
<div class="wrap">

  <div class="card">
    <h1>🇺🇸 미국 주식시장 에이전트 리포트</h1>
    <h2>📅 {today} | {report_type.upper()}</h2>
    <span class="badge">{sent.upper()}</span>
    <span class="vix-badge">VIX {vix_level:.1f} · {vix_regime.upper()}</span>
    <span class="conf">신뢰도 {conf*100:.0f}%</span>
  </div>

  <div class="disclaimer">본 리포트는 정보 제공 목적이며 투자 권유가 아닙니다.</div>

  {alerts_html}

  {indices_html}

  {sectors_html}

  <div class="grid2">
    {mag7_html}
    {top20_html}
  </div>

  {fred_html}

  <div class="card"><h3>📝 요약</h3><ul>{summary_html}</ul></div>

  {"" if not tg else f'<div class="card"><h3>📱 텔레그램 요약</h3><div class="tg-box">{tg}</div></div>'}

</div>
</body>
</html>"""
