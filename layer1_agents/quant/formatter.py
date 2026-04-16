"""
layer1_agents/quant/formatter.py
멀티 전략 스크리닝 결과 → Telegram 메시지 + AgentReport + HTML 변환.

지원 포맷
---------
- MultiScreeningReport (multi_screener.py) → 권장 (멀티 전략 지원)
- 전략별 섹션 구분, 조건별 상세 출력
- 전체 종목 포함 (제한 없음) — 4000자 초과 시 메시지 분할
- HTML 리포트 별도 생성 (quant_report.html)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from layer1_agents.quant.strategies.base_strategy import StrategyResult
from layer1_agents.quant.multi_screener import MultiScreeningReport
from shared.schema import (
    AgentReport, InvestmentIdea, KeySignal,
    MarketOutlook, ReportType, Sentiment,
)

# 텔레그램 단일 메시지 최대 길이 (Telegram 공식 한도 4096, 여유 96 확보)
_TG_MAX_CHARS = 4000


# ─────────────────────────────────────────────────
# Telegram 메시지 빌더 (전체 종목 포함, 분할 전송용)
# ─────────────────────────────────────────────────

def build_telegram_messages(report: MultiScreeningReport) -> list[str]:
    """
    MultiScreeningReport → 4000자 단위로 분할된 Telegram 메시지 리스트.

    종목 수에 관계없이 전체를 출력하되, 4000자를 초과하면 새 메시지로 이어서 전송.
    """
    # 헤더 블록 (항상 첫 메시지에 포함)
    summary = report.strategy_summary()
    kr_total = report.kr_universe_count
    total_passed = sum(summary.values())

    header_lines: list[str] = [
        f"📊 *퀀트 스크리닝* | {report.trading_date}",
        "",
        f"📌 국내 유니버스: *{kr_total}종목* (시총 ≥ 1조)",
    ]
    for sid, cnt in summary.items():
        strategy_name = _get_strategy_name(report, sid)
        header_lines.append(f"   [{sid}] {strategy_name} → *{cnt}종목 통과*")

    if total_passed == 0:
        header_lines += [
            "",
            "⚠️ 오늘은 어떤 전략도 통과 종목이 없습니다.",
            f"⏱ 수집/분석: {report.elapsed_sec:.0f}초",
        ]
        return ["\n".join(header_lines)]

    # 전략별 종목 블록 생성 (각 종목 = 3줄)
    strategy_blocks: list[str] = []
    for sid, results in report.by_strategy.items():
        passed = [r for r in results if r.passed]
        if not passed:
            continue

        strategy_name = _get_strategy_name(report, sid)
        strategy_blocks.append("")
        strategy_blocks.append("━━━━━━━━━━━━━━━━━━━━━━")
        strategy_blocks.append(f"🎯 *[{sid}] {strategy_name}* ({len(passed)}종목)")
        strategy_blocks.append("━━━━━━━━━━━━━━━━━━━━━━")

        for r in passed:
            strategy_blocks.append(_format_stock_line(r))
            strategy_blocks.append(f"   {r.condition_emoji_line()}")
            strategy_blocks.append(f"   {_condition_details(r)}")

    footer_lines = [
        "",
        f"⏱ 수집/분석: {report.elapsed_sec:.0f}초 | KIS Open API",
    ]

    # ── 4000자 단위로 분할 ───────────────────────
    messages: list[str] = []
    current_lines = header_lines.copy()

    for line in strategy_blocks:
        candidate = "\n".join(current_lines + [line])
        if len(candidate) > _TG_MAX_CHARS and len(current_lines) > len(header_lines):
            # 현재 버퍼 저장 후 새 메시지 시작
            messages.append("\n".join(current_lines))
            current_lines = [
                f"📊 *퀀트 스크리닝 (이어서)* | {report.trading_date}",
                line,
            ]
        else:
            current_lines.append(line)

    # 푸터는 마지막 메시지에 붙임
    current_lines += footer_lines
    messages.append("\n".join(current_lines))

    return messages


def build_telegram_message(report: MultiScreeningReport) -> str:
    """
    하위 호환용 — AgentReport.telegram_summary 저장용 (첫 메시지만).
    실제 전송은 build_telegram_messages() 를 사용한다.
    """
    msgs = build_telegram_messages(report)
    return msgs[0] if msgs else ""


def _get_strategy_name(report: MultiScreeningReport, sid: str) -> str:
    """MultiScreeningReport에서 전략명 추출."""
    from layer1_agents.quant.multi_screener import ACTIVE_STRATEGIES
    for s in ACTIVE_STRATEGIES:
        if s.STRATEGY_ID == sid:
            return s.STRATEGY_NAME
    return sid


def _format_stock_line(r: StrategyResult) -> str:
    """📈 삼성전자 (005930) ₩72,000 | 시총 430.0조 형태"""
    return (
        f"📈 *{r.name}* ({r.ticker})  {r.price_str()}  |  시총 {r.market_cap_str()}"
    )


def _condition_details(r: StrategyResult) -> str:
    """핵심 조건 값을 한 줄로 요약 (Telegram 보조 라인)."""
    parts: list[str] = []

    c1 = r.conditions.get("C1")
    if c1 and c1.value is not None:
        parts.append(f"저점대비 {c1.value:+.0f}%")

    c4 = r.conditions.get("C4")
    if c4 and c4.value is not None:
        parts.append(f"신고가 {c4.value:+.1f}%")

    c3 = r.conditions.get("C3")
    if c3 and c3.value is not None:
        parts.append(f"20봉 {c3.value:+.1f}%")

    return "  ".join(parts) if parts else ""


# ─────────────────────────────────────────────────
# HTML 리포트 빌더
# ─────────────────────────────────────────────────

def save_html_report(report: MultiScreeningReport) -> Optional[Path]:
    """
    MultiScreeningReport → outputs/daily/YYYY-MM-DD/quant_report.html 저장.
    저장된 Path 반환. 실패 시 None.
    """
    try:
        from shared.utils import today_str
        today = today_str()
        html_dir = Path("outputs") / "daily" / today
        html_dir.mkdir(parents=True, exist_ok=True)
        html_path = html_dir / "quant_report.html"
        html_path.write_text(_build_html(report, today), encoding="utf-8")
        return html_path
    except Exception as e:
        import logging
        logging.getLogger("agent.quant").warning(f"HTML 저장 실패: {e}")
        return None


def _build_html(report: MultiScreeningReport, today: str) -> str:
    """MultiScreeningReport → HTML 문자열."""
    summary = report.strategy_summary()
    total_passed = sum(summary.values())

    # ── 전략 요약 배지 ────────────────────────────
    badge_html = ""
    for sid, cnt in summary.items():
        sname = _get_strategy_name(report, sid)
        badge_html += (
            f"<span class='badge'>[{sid}] {sname} "
            f"<strong>{cnt}종목</strong></span> "
        )

    # ── 전략별 종목 테이블 ────────────────────────
    strategy_sections = ""
    for sid, results in report.by_strategy.items():
        passed = [r for r in results if r.passed]
        if not passed:
            continue

        sname = _get_strategy_name(report, sid)
        rows = ""
        for i, r in enumerate(passed, 1):
            # 조건 통과 아이콘
            cond_html = ""
            for cid in sorted(r.conditions.keys()):
                cond = r.conditions[cid]
                icon = "✅" if cond.passed else "❌"
                val_str = f" ({cond.value:+.1f}%)" if isinstance(cond.value, float) else ""
                cond_html += f"<span title='{cid}{val_str}'>{icon}{cid}</span> "

            # 숫자 포맷
            c1_val = r.conditions.get("C1")
            c1_str = f"{c1_val.value:+.0f}%" if c1_val and c1_val.value is not None else "—"
            c4_val = r.conditions.get("C4")
            c4_str = f"{c4_val.value:+.1f}%" if c4_val and c4_val.value is not None else "—"
            c3_val = r.conditions.get("C3")
            c3_str = f"{c3_val.value:+.1f}%" if c3_val and c3_val.value is not None else "—"

            rows += f"""
            <tr>
              <td class="rank">{i}</td>
              <td><b>{r.name}</b><br><span class="ticker">{r.ticker}</span></td>
              <td class="num">{r.price_str()}</td>
              <td class="num">{r.market_cap_str()}</td>
              <td class="num">{c1_str}</td>
              <td class="num">{c4_str}</td>
              <td class="num">{c3_str}</td>
              <td class="cond">{cond_html}</td>
            </tr>"""

        strategy_sections += f"""
        <div class="card">
          <h2>🎯 [{sid}] {sname} <span class="count">{len(passed)}종목</span></h2>
          <table>
            <thead>
              <tr>
                <th>#</th><th>종목</th><th>현재가</th><th>시가총액</th>
                <th>저점대비</th><th>신고가괴리</th><th>20봉추세</th><th>조건</th>
              </tr>
            </thead>
            <tbody>{rows}</tbody>
          </table>
        </div>"""

    no_pass_msg = ""
    if total_passed == 0:
        no_pass_msg = "<div class='card'><p style='color:#64748b;text-align:center;padding:24px'>⚠️ 오늘은 어떤 전략도 통과 종목이 없습니다.</p></div>"

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>퀀트 스크리닝 리포트 {today}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #0f172a; color: #e2e8f0; padding: 24px; }}
  .card {{ background: #1e293b; border-radius: 12px; padding: 20px; margin-bottom: 16px; border: 1px solid #334155; overflow-x: auto; }}
  h1 {{ font-size: 1.6em; color: #f1f5f9; margin-bottom: 4px; }}
  h2 {{ font-size: 1.05em; color: #94a3b8; margin-bottom: 14px; display: flex; align-items: center; gap: 8px; }}
  .count {{ background: #334155; color: #f1f5f9; font-size: 0.8em; padding: 2px 10px; border-radius: 12px; font-weight: 700; }}
  .badge {{ display: inline-block; background: #1e3a5f; color: #7dd3fc; border: 1px solid #2563eb44;
            padding: 4px 12px; border-radius: 20px; font-size: 0.85em; margin: 2px; }}
  .meta {{ color: #64748b; font-size: 0.85em; margin-top: 6px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88em; min-width: 700px; }}
  th {{ background: #0f172a; color: #94a3b8; padding: 9px 10px; text-align: left; font-weight: 600;
        white-space: nowrap; }}
  td {{ padding: 9px 10px; border-bottom: 1px solid #334155; vertical-align: middle; }}
  tr:last-child td {{ border-bottom: none; }}
  tr:hover td {{ background: #ffffff08; }}
  td.rank {{ color: #475569; font-size: 0.85em; width: 32px; text-align: center; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  td.cond {{ font-size: 0.82em; color: #94a3b8; }}
  .ticker {{ color: #475569; font-size: 0.82em; }}
  .footer {{ text-align: center; color: #334155; font-size: 0.8em; margin-top: 8px; }}
</style>
</head>
<body>

<div class="card">
  <h1>📊 퀀트 스크리닝 리포트</h1>
  <div class="meta">📅 {today} &nbsp;|&nbsp; 국내 유니버스 <b>{report.kr_universe_count}종목</b> (시총 ≥ 1조)
    &nbsp;|&nbsp; ⏱ {report.elapsed_sec:.0f}초 | KIS Open API</div>
  <div style="margin-top:12px">{badge_html}</div>
</div>

{strategy_sections}
{no_pass_msg}

<div class="footer">Generated by Investment Agents — Quant Agent &nbsp;|&nbsp; {today}</div>
</body>
</html>"""


# ─────────────────────────────────────────────────
# AgentReport 빌더
# ─────────────────────────────────────────────────

def build_agent_report(report: MultiScreeningReport) -> AgentReport:
    """
    MultiScreeningReport → AgentReport (표준 스키마).
    """
    all_passed = report.all_passed
    kr_pass    = report.kr_passed
    us_pass    = report.us_passed
    total      = len(all_passed)

    # ── sentiment ──────────────────────────────────
    if total >= 5:
        sentiment = Sentiment.BULLISH
    elif total >= 1:
        sentiment = Sentiment.NEUTRAL
    else:
        sentiment = Sentiment.BEARISH

    # ── summary (3줄) ─────────────────────────────
    strategy_lines = []
    for sid, cnt in report.strategy_summary().items():
        strategy_name = _get_strategy_name(report, sid)
        strategy_lines.append(f"[{sid}] {strategy_name}: {cnt}종목 통과")

    summary = [
        f"국내 유니버스 {report.kr_universe_count}종목 대상 퀀트 스크리닝 완료",
        " | ".join(strategy_lines) if strategy_lines else "통과 종목 없음",
        f"총 {total}종목 최종 통과" if total > 0 else "모든 전략 통과 종목 없음",
    ]

    # ── key_signals ────────────────────────────────
    key_signals: list[KeySignal] = [
        KeySignal(
            name="KR 통과 종목",
            value=len(kr_pass),
            unit="종목",
            significance="high",
            description="국내 퀀트 전략 통과 종목 합산",
        ),
    ]

    c4_vals = [
        r.conditions["C4"].value
        for r in all_passed
        if "C4" in r.conditions and r.conditions["C4"].value is not None
    ]
    if c4_vals:
        avg_ath = round(sum(c4_vals) / len(c4_vals), 1)
        key_signals.append(
            KeySignal(
                name="ATH 근접도 평균",
                value=avg_ath,
                unit="%",
                significance="medium",
                description="통과 종목의 역대 신고가 대비 평균 괴리율",
            )
        )

    for sid, cnt in report.strategy_summary().items():
        strategy_name = _get_strategy_name(report, sid)
        key_signals.append(
            KeySignal(
                name=f"[{sid}] 통과",
                value=cnt,
                unit="종목",
                significance="medium",
                description=strategy_name,
            )
        )

    # ── investment_ideas (전체) ────────────────────
    investment_ideas = [
        InvestmentIdea(
            ticker=r.ticker,
            name=r.name,
            direction="long",
            rationale=_build_rationale(r),
            time_horizon="1M",
        )
        for r in all_passed
    ]

    # ── risks ──────────────────────────────────────
    risks = [
        "모멘텀 과열 시 급반락 가능 (C1의 +100% 요건은 강한 선행 상승 내포)",
        "52주 최고 거래량은 매집(Accumulation)뿐 아니라 배포(Distribution) 시점일 수 있음",
        "역대 신고가 근접 구간은 강한 저항선으로 작용할 수 있음 (C4)",
        "거시 환경 악화(금리 급등, 지정학 리스크) 시 모멘텀 전략 전반 약화",
    ]

    # ── market_outlook ─────────────────────────────
    if total >= 5:
        base = f"6개 조건 충족 종목 {total}개 — 모멘텀 강세 국면 진입 신호"
        bull = "통과 종목 추가 확대 시 섹터 로테이션 또는 시장 전반 랠리 가능"
        bear = "거래량 급증이 배포 신호로 반전될 경우 단기 조정 위험"
    elif total >= 1:
        base = f"6개 조건 충족 종목 {total}개 — 일부 종목에서 모멘텀 발생"
        bull = "시장 저항선 돌파 시 추가 종목 진입 가능성"
        bear = "광범위한 모멘텀 확산 전까지 관망 우위"
    else:
        base = "조건 충족 종목 없음 — 전반적 모멘텀 부재"
        bull = "유니버스 확대 또는 조건 완화 시 대안 탐색"
        bear = "시장 조정 국면 또는 횡보장 진행 중"

    market_outlook = MarketOutlook(base=base, bull=bull, bear=bear)

    # telegram_summary: 첫 번째 메시지만 저장 (분할 전송은 agent.py에서 처리)
    telegram_summary = build_telegram_message(report)

    return AgentReport(
        agent_id         = "quant",
        report_type      = ReportType.DAILY,
        period           = report.trading_date,
        summary          = summary,
        sentiment        = sentiment,
        confidence       = 0.85,
        key_signals      = key_signals,
        market_outlook   = market_outlook,
        investment_ideas = investment_ideas,
        risks            = risks,
        telegram_summary = telegram_summary,
        raw_data_refs    = ["KIS:FHKST03010100", "fdr:KRX"],
        raw_data         = {},
    )


def _build_rationale(r: StrategyResult) -> str:
    """통과 종목의 조건 근거 한 줄 요약."""
    parts: list[str] = []

    c1 = r.conditions.get("C1")
    if c1 and c1.passed and c1.value is not None:
        parts.append(f"60봉 저점 대비 +{c1.value:.0f}%")

    c4 = r.conditions.get("C4")
    if c4 and c4.value is not None:
        parts.append(f"신고가 {c4.value:+.1f}%")

    c2 = r.conditions.get("C2")
    if c2 and c2.passed:
        parts.append("52주 최고거래량 달성")

    strategy_label = f"[{r.strategy_id}] {r.strategy_name}"
    base = ", ".join(parts) if parts else "전략 조건 충족"
    return f"{strategy_label} — {base}"
