"""
layer1_agents/krx/formatter.py
KRX 스크리닝 결과 → Telegram 메시지 / HTML 리포트 / AgentReport 변환.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from layer1_agents.krx.screener import KRXScreenReport
from layer1_agents.quant.strategies.base_strategy import StrategyResult
from shared.schema import (
    AgentReport, InvestmentIdea, KeySignal,
    MarketOutlook, ReportType, Sentiment,
)

_TG_MAX_CHARS = 4000


# ─────────────────────────────────────────────────
# Telegram 메시지 빌더
# ─────────────────────────────────────────────────

def build_telegram_messages(report: KRXScreenReport) -> list[str]:
    """KRXScreenReport → 4000자 단위 분할 Telegram 메시지 리스트."""
    passed = report.passed
    total  = len(passed)

    header: list[str] = [
        f"🇰🇷 *KRX 7-Factor 스크리너* | {report.trading_date}",
        "",
        f"📌 유니버스: *{report.universe_count}종목* (시총 ≥ 5천억)",
        f"✅ 통과: *{total}종목*",
        "",
        "📋 *스크리닝 조건*",
        "① 50봉 저점+50% | ② 역대최고거래량 | ③ 20봉 상승추세",
        "④ 52주신고가 -10%~0% | ⑤ 모멘텀↑ | ⑥ 시총≥5천억 | ⑦ MA10↑",
    ]

    if total == 0:
        header += [
            "",
            "⚠️ 오늘은 7개 조건을 동시 충족하는 종목이 없습니다.",
            f"⏱ 분석: {report.elapsed_sec:.0f}초",
        ]
        return ["\n".join(header)]

    stock_lines: list[str] = ["", "━━━━━━━━━━━━━━━━━━━━━━"]
    for r in passed:
        stock_lines.append(_fmt_stock(r))
        stock_lines.append(f"   {r.condition_emoji_line()}")
        stock_lines.append(f"   {_fmt_details(r)}")

    footer: list[str] = [
        "",
        f"⏱ 수집/분석: {report.elapsed_sec:.0f}초 | KIS Open API",
    ]

    messages: list[str] = []
    current = header.copy()

    for line in stock_lines:
        if len("\n".join(current + [line])) > _TG_MAX_CHARS and len(current) > len(header):
            messages.append("\n".join(current))
            current = [f"🇰🇷 *KRX 스크리너 (이어서)* | {report.trading_date}", line]
        else:
            current.append(line)

    current += footer
    messages.append("\n".join(current))
    return messages


def _fmt_stock(r: StrategyResult) -> str:
    cap_str = f"{r.market_cap / 1e8:,.0f}억"
    return f"📈 *{r.name}* ({r.ticker})  ₩{r.close:,.0f}  |  시총 {cap_str}"


def _fmt_details(r: StrategyResult) -> str:
    parts: list[str] = []
    c1 = r.conditions.get("C1")
    if c1 and c1.value is not None:
        parts.append(f"저점대비 {c1.value:+.0f}%")
    c4 = r.conditions.get("C4")
    if c4 and c4.value is not None:
        parts.append(f"신고가 {c4.value:+.1f}%")
    c7 = r.conditions.get("C7")
    if c7 and c7.value is not None:
        parts.append(f"MA10 {c7.value:+.1f}%")
    return "  ".join(parts) if parts else ""


# ─────────────────────────────────────────────────
# HTML 리포트
# ─────────────────────────────────────────────────

def save_html_report(report: KRXScreenReport) -> Optional[Path]:
    """outputs/daily/YYYY-MM-DD/krx_report.html 저장. 실패 시 None."""
    try:
        from shared.utils import today_str
        html_dir = Path("outputs") / "daily" / today_str()
        html_dir.mkdir(parents=True, exist_ok=True)
        html_path = html_dir / "krx_report.html"
        html_path.write_text(_build_html(report), encoding="utf-8")
        return html_path
    except Exception as e:
        import logging
        logging.getLogger("krx.formatter").warning(f"HTML 저장 실패: {e}")
        return None


def _build_html(report: KRXScreenReport) -> str:
    passed = report.passed
    total  = len(passed)
    today  = report.trading_date

    rows = ""
    for i, r in enumerate(passed, 1):
        c1 = r.conditions.get("C1")
        c3 = r.conditions.get("C3")
        c4 = r.conditions.get("C4")
        c7 = r.conditions.get("C7")
        cond_html = "".join(
            f"<span title='{cid}: {c.detail}'>{'✅' if c.passed else '❌'}{cid}</span> "
            for cid, c in sorted(r.conditions.items())
        )
        c1_s = f"{c1.value:+.1f}%" if c1 and c1.value is not None else "—"
        c4_s = f"{c4.value:+.2f}%" if c4 and c4.value is not None else "—"
        c3_s = f"{c3.value:+.1f}%" if c3 and c3.value is not None else "—"
        c7_s = f"{c7.value:+.2f}%" if c7 and c7.value is not None else "—"
        rows += f"""
        <tr>
          <td class="rank">{i}</td>
          <td><b>{r.name}</b><br><span class="ticker">{r.ticker}</span></td>
          <td class="num">₩{r.close:,.0f}</td>
          <td class="num">{r.market_cap / 1e8:,.0f}억</td>
          <td class="num">{c1_s}</td>
          <td class="num">{c4_s}</td>
          <td class="num">{c3_s}</td>
          <td class="num">{c7_s}</td>
          <td class="cond">{cond_html}</td>
        </tr>"""

    table_section = f"""
<div class="card">
  <table>
    <thead>
      <tr>
        <th>#</th><th>종목</th><th>현재가</th><th>시가총액</th>
        <th>①저점대비</th><th>④신고가괴리</th><th>③20봉추세</th><th>⑦MA10</th><th>조건</th>
      </tr>
    </thead>
    <tbody>{rows}</tbody>
  </table>
</div>""" if total > 0 else "<div class='card'><p style='color:#64748b;text-align:center;padding:24px'>⚠️ 오늘은 조건 충족 종목이 없습니다.</p></div>"

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>KRX 스크리닝 {today}</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{font-family:'Segoe UI',Arial,sans-serif;background:#0f172a;color:#e2e8f0;padding:24px}}
  .card{{background:#1e293b;border-radius:12px;padding:20px;margin-bottom:16px;
         border:1px solid #334155;overflow-x:auto}}
  h1{{font-size:1.6em;color:#f1f5f9;margin-bottom:4px}}
  .meta{{color:#64748b;font-size:.85em;margin-top:6px}}
  .cond-list{{font-size:.82em;color:#94a3b8;margin-top:10px;line-height:1.9}}
  table{{width:100%;border-collapse:collapse;font-size:.88em;min-width:780px}}
  th{{background:#0f172a;color:#94a3b8;padding:9px 10px;text-align:left;
      font-weight:600;white-space:nowrap}}
  td{{padding:9px 10px;border-bottom:1px solid #334155;vertical-align:middle}}
  tr:last-child td{{border-bottom:none}}
  tr:hover td{{background:#ffffff08}}
  td.rank{{color:#475569;font-size:.85em;width:32px;text-align:center}}
  td.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
  td.cond{{font-size:.8em;color:#94a3b8}}
  .ticker{{color:#475569;font-size:.82em}}
  .footer{{text-align:center;color:#334155;font-size:.8em;margin-top:8px}}
</style>
</head>
<body>
<div class="card">
  <h1>🇰🇷 KRX 7-Factor 스크리닝 리포트</h1>
  <div class="meta">
    📅 {today} &nbsp;|&nbsp;
    유니버스 <b>{report.universe_count}종목</b> (시총 ≥ 5천억) &nbsp;|&nbsp;
    통과 <b>{total}종목</b> &nbsp;|&nbsp;
    ⏱ {report.elapsed_sec:.0f}초 | KIS Open API
  </div>
  <div class="cond-list">
    ① 50봉 저점 대비 +50% 이상 &nbsp;&nbsp;
    ② 50봉 내 역대 최고 거래량 갱신 &nbsp;&nbsp;
    ③ 현재 종가 &gt; 20봉전 종가<br>
    ④ 52주 신고가 대비 -10% ~ 0% &nbsp;&nbsp;
    ⑤ 현재 등락률 &gt; 60봉전 등락률 &nbsp;&nbsp;
    ⑥ 시총 ≥ 5천억 &nbsp;&nbsp;
    ⑦ 종가 &gt; MA10
  </div>
</div>
{table_section}
<div class="footer">Generated by Investment Agents — KRX Agent | {today}</div>
</body>
</html>"""


# ─────────────────────────────────────────────────
# AgentReport 빌더
# ─────────────────────────────────────────────────

def build_agent_report(report: KRXScreenReport) -> AgentReport:
    """KRXScreenReport → AgentReport (표준 스키마)."""
    passed = report.passed
    total  = len(passed)

    sentiment = (
        Sentiment.BULLISH if total >= 5
        else Sentiment.NEUTRAL if total >= 1
        else Sentiment.BEARISH
    )

    names_str = ", ".join(f"{r.name}({r.ticker})" for r in passed[:5])
    summary = [
        f"KRX 7-Factor 스크리닝 — {report.universe_count}종목 중 {total}종목 통과 ({report.trading_date})",
        names_str if names_str else "통과 종목 없음",
        "조건: 50봉저점+50% | 역대최고거래량 | 20봉추세 | 52주신고가근접 | 모멘텀↑ | 5천억↑ | MA10↑",
    ]

    key_signals: list[KeySignal] = [
        KeySignal(
            name="KRX 통과 종목", value=total, unit="종목",
            significance="high", description="7개 조건 동시 충족",
        ),
        KeySignal(
            name="유니버스", value=report.universe_count, unit="종목",
            significance="medium", description="시총 5천억 이상 국내 주식",
        ),
    ]
    c4_vals = [
        r.conditions["C4"].value for r in passed
        if "C4" in r.conditions and r.conditions["C4"].value is not None
    ]
    if c4_vals:
        key_signals.append(KeySignal(
            name="52주 신고가 괴리율 평균",
            value=round(sum(c4_vals) / len(c4_vals), 1),
            unit="%", significance="medium",
            description="통과 종목의 52주 신고가 대비 평균 괴리율",
        ))

    investment_ideas = [
        InvestmentIdea(
            ticker=r.ticker,
            name=r.name,
            direction="long",
            rationale=_build_rationale(r),
            time_horizon="1M",
        )
        for r in passed
    ]

    if total >= 5:
        base = f"7개 조건 충족 {total}종목 — 국내 모멘텀 강세 구간"
        bull = "거래량 폭증 + 신고가 갱신 시 추가 상승 가능"
        bear = "과열 국면 전환 시 급반락 주의"
    elif total >= 1:
        base = f"7개 조건 충족 {total}종목 — 선별적 모멘텀 발생"
        bull = "52주 신고가 돌파 시 강한 추가 상승"
        bear = "모멘텀 소멸 시 MA10 이탈 위험"
    else:
        base = "조건 충족 종목 없음 — 국내 모멘텀 부재"
        bull = "조건 완화 또는 시장 여건 개선 후 재탐색"
        bear = "횡보 또는 조정 국면 진행 중"

    msgs = build_telegram_messages(report)
    tg_summary = msgs[0] if msgs else f"🇰🇷 KRX 스크리너 {report.trading_date}: {total}종목 통과"

    return AgentReport(
        agent_id="krx",
        report_type=ReportType.DAILY,
        period=report.trading_date,
        summary=summary,
        sentiment=sentiment,
        confidence=0.85,
        key_signals=key_signals,
        market_outlook=MarketOutlook(base=base, bull=bull, bear=bear),
        investment_ideas=investment_ideas,
        risks=[
            "50봉 저점 대비 +50% 이상은 이미 강한 선행 상승 내포 — 추격 매수 주의",
            "52주 신고가 근접 구간은 강한 저항선으로 작용 가능",
            "거래량 폭발이 배포(Distribution) 신호일 수 있음",
            "거시 환경 악화 시 모멘텀 전략 전반 약화",
            "KIS API 수정주가 반영 여부 확인 필요",
        ],
        telegram_summary=tg_summary,
        raw_data_refs=["KIS:FHKST03010100", "fdr:KRX"],
        raw_data={},
    )


def _build_rationale(r: StrategyResult) -> str:
    parts: list[str] = []
    c1 = r.conditions.get("C1")
    if c1 and c1.passed and c1.value is not None:
        parts.append(f"50봉 저점 대비 +{c1.value:.0f}%")
    c4 = r.conditions.get("C4")
    if c4 and c4.value is not None:
        parts.append(f"52주 신고가 {c4.value:+.1f}%")
    c7 = r.conditions.get("C7")
    if c7 and c7.value is not None:
        parts.append(f"MA10 {c7.value:+.1f}%")
    return "KRX 7-Factor — " + (", ".join(parts) if parts else "7개 조건 충족")
