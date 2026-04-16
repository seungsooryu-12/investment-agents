"""
view_report.py — 저장된 리포트를 터미널에서 보기 좋게 출력

실행:
    python view_report.py                          # 오늘 날짜 원자재 리포트
    python view_report.py --date 2026-04-04        # 특정 날짜
    python view_report.py --agent semiconductor    # 다른 에이전트
    python view_report.py --html                   # HTML 파일로 저장 후 브라우저 오픈
"""

import sys
import json
import argparse
import webbrowser
from pathlib import Path
from datetime import date
from typing import Optional

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))


def load_report(agent: str, report_date: str) -> dict:
    path = ROOT / "outputs" / "daily" / report_date / f"{agent}.json"
    if not path.exists():
        print(f"❌ 리포트 없음: {path}")
        print(f"\n존재하는 리포트 목록:")
        for p in sorted((ROOT / "outputs" / "daily").glob("*/*.json")):
            if not p.name.endswith(".raw.json"):
                print(f"   {p.relative_to(ROOT)}")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ──────────────────────────────────────────────────────────────
# 공통 헬퍼
# ──────────────────────────────────────────────────────────────

def _pct_str(val: Optional[float], width: int = 7) -> str:
    """변동률을 부호+색상 문자열로 포맷"""
    if val is None:
        return "-".center(width)
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}%".rjust(width)


def _pct_arrow(val: Optional[float]) -> str:
    if val is None:
        return "  -  "
    if val > 0.5:
        return f"🟢 +{val:.2f}%"
    if val < -0.5:
        return f"🔴 {val:.2f}%"
    return f"➖ {val:.2f}%"


# ──────────────────────────────────────────────────────────────
# 터미널 출력
# ──────────────────────────────────────────────────────────────

CATEGORY_LABEL = {
    "energy":            "⚡ 에너지",
    "precious_metals":   "✨ 귀금속",
    "industrial_metals": "🔩 산업금속",
    "agriculture":       "🌾 농산물",
}

TICKER_CATEGORY = {
    "CL=F": "energy",  "BZ=F": "energy",  "NG=F": "energy",  "RB=F": "energy",
    "GC=F": "precious_metals", "SI=F": "precious_metals", "PL=F": "precious_metals",
    "HG=F": "industrial_metals", "ALI=F": "industrial_metals",
    "ZC=F": "agriculture", "ZW=F": "agriculture", "ZS=F": "agriculture",
}


def print_price_table(prices: list[dict]):
    if not prices:
        return

    # 카테고리별로 묶기
    groups: dict[str, list] = {}
    for row in prices:
        cat = TICKER_CATEGORY.get(row["ticker"], "기타")
        groups.setdefault(cat, []).append(row)

    print("\n── 원자재 가격 현황 ──────────────────────────────────────────")
    print(f"  {'종목':<12}{'현재가':>12}{'단위':<10}{'1D':>9}{'1W':>9}{'1M':>9}")
    print(f"  {'─'*12}{'─'*12}{'─'*10}{'─'*9}{'─'*9}{'─'*9}")

    for cat, rows in groups.items():
        label = CATEGORY_LABEL.get(cat, cat)
        print(f"\n  {label}")
        for r in rows:
            name  = r["name"]
            price = r["price"]
            unit  = r["unit"]
            d1    = _pct_str(r.get("1d_pct"))
            w1    = _pct_str(r.get("1w_pct"))
            m1    = _pct_str(r.get("1m_pct"))
            print(f"  {name:<12}{price:>12.4g}{unit:<10}{d1}{w1}{m1}")


def print_report(data: dict):
    """터미널 출력"""
    SENT_EMOJI = {"bullish": "🟢", "bearish": "🔴", "neutral": "⚪", "mixed": "🟡"}

    print("\n" + "=" * 65)
    print(f"  🛢️  COMMODITIES 에이전트 리포트")
    print(f"  📅 {data.get('period')}  |  {data.get('report_type', '').upper()}")
    print("=" * 65)

    sent  = data.get("sentiment", "")
    conf  = data.get("confidence", 0)
    emoji = SENT_EMOJI.get(sent, "⚪")
    print(f"\n  심리: {emoji} {sent.upper()}   신뢰도: {conf*100:.0f}%")

    # 가격 테이블
    prices = data.get("prices", [])
    if prices:
        print_price_table(prices)

    print("\n── 요약 ─────────────────────────────────────────────────")
    for i, s in enumerate(data.get("summary", []), 1):
        print(f"  {i}. {s}")

    sigs = data.get("key_signals", [])
    if sigs:
        print("\n── 핵심 시그널 ──────────────────────────────────────────")
        for sig in sigs:
            name   = sig.get("name", "")
            sig_val = sig.get("significance", sig.get("impact", ""))
            detail = sig.get("description", sig.get("detail", ""))
            print(f"  • [{sig_val.upper()}] {name}")
            if detail:
                print(f"      {detail}")

    ideas = data.get("investment_ideas", [])
    if ideas:
        print("\n── 투자 아이디어 ────────────────────────────────────────")
        for idea in ideas:
            ticker = idea.get("ticker", idea.get("instrument", ""))
            name   = idea.get("name", "")
            direct = idea.get("direction", "")
            rat    = idea.get("rationale", "")
            tf     = idea.get("time_horizon", idea.get("timeframe", ""))
            conf2  = idea.get("confidence", 0)
            arrow  = "▲" if direct == "long" else "▼"
            label  = f"{ticker} {name}".strip()
            print(f"  {arrow} {label}  ({tf})  신뢰 {conf2*100:.0f}%")
            print(f"    → {rat}")

    risks = data.get("risks", [])
    if risks:
        print("\n── 주요 리스크 ──────────────────────────────────────────")
        for r in risks:
            if isinstance(r, dict):
                risk = r.get("risk", "")
                sev  = r.get("severity", "")
                prob = r.get("probability", "")
                print(f"  ⚠️  {risk}  [{sev} / {prob}]")
            else:
                print(f"  ⚠️  {r}")

    tg = data.get("telegram_summary", "")
    if tg:
        print("\n── 텔레그램 요약 ────────────────────────────────────────")
        for line in tg.splitlines():
            print(f"  {line}")

    print("\n" + "=" * 65)


# ──────────────────────────────────────────────────────────────
# HTML 출력
# ──────────────────────────────────────────────────────────────

def _html_pct_cell(val: Optional[float]) -> str:
    if val is None:
        return '<td style="color:#475569">-</td>'
    color = "#22c55e" if val > 0.5 else ("#ef4444" if val < -0.5 else "#94a3b8")
    sign  = "+" if val >= 0 else ""
    return f'<td style="color:{color};font-weight:600;text-align:right">{sign}{val:.2f}%</td>'


def _build_price_table_html(prices: list[dict]) -> str:
    if not prices:
        return ""

    groups: dict[str, list] = {}
    for row in prices:
        cat = TICKER_CATEGORY.get(row["ticker"], "기타")
        groups.setdefault(cat, []).append(row)

    rows_html = ""
    for cat, items in groups.items():
        label = CATEGORY_LABEL.get(cat, cat)
        rows_html += f'<tr><td colspan="6" style="background:#0f172a;color:#7dd3fc;font-weight:700;padding:10px 10px 4px">{label}</td></tr>'
        for r in items:
            price_str = f"{r['price']:.4g}"
            rows_html += f"""<tr>
  <td style="font-weight:600">{r['name']}</td>
  <td style="color:#94a3b8;font-size:0.8rem">{r['ticker']}</td>
  <td style="text-align:right">{price_str}</td>
  <td style="color:#64748b;font-size:0.8rem">{r['unit']}</td>
  {_html_pct_cell(r.get('1d_pct'))}
  {_html_pct_cell(r.get('1w_pct'))}
  {_html_pct_cell(r.get('1m_pct'))}
</tr>"""

    return f"""
<div class="card">
  <h3>📈 원자재 가격 현황</h3>
  <table>
    <thead><tr style="color:#64748b;font-size:0.82rem">
      <th style="text-align:left;padding:4px 10px">종목</th>
      <th style="text-align:left;padding:4px 10px">티커</th>
      <th style="text-align:right;padding:4px 10px">현재가</th>
      <th style="text-align:left;padding:4px 10px">단위</th>
      <th style="text-align:right;padding:4px 10px">1D</th>
      <th style="text-align:right;padding:4px 10px">1W</th>
      <th style="text-align:right;padding:4px 10px">1M</th>
    </tr></thead>
    <tbody>{rows_html}</tbody>
  </table>
</div>"""


def export_html(data: dict, report_date: str) -> Path:
    """HTML 파일 생성"""
    SENT_COLOR = {"bullish": "#22c55e", "bearish": "#ef4444",
                  "neutral": "#94a3b8", "mixed": "#f59e0b"}
    sent  = data.get("sentiment", "neutral")
    conf  = data.get("confidence", 0)
    color = SENT_COLOR.get(sent, "#94a3b8")

    summary_html = "".join(f"<li>{s}</li>" for s in data.get("summary", []))

    price_table_html = _build_price_table_html(data.get("prices", []))

    signals_html = ""
    for sig in data.get("key_signals", []):
        sig_val = sig.get("significance", sig.get("impact", ""))
        detail  = sig.get("description", sig.get("detail", ""))
        signals_html += f"""
        <tr>
            <td><span class="tag">{sig_val.upper()}</span></td>
            <td><strong>{sig.get('name','')}</strong><br><small>{detail}</small></td>
        </tr>"""

    ideas_html = ""
    for idea in data.get("investment_ideas", []):
        d      = idea.get("direction","")
        arrow  = "▲" if d == "long" else "▼"
        color2 = "#22c55e" if d == "long" else "#ef4444"
        ticker = idea.get("ticker", idea.get("instrument",""))
        name   = idea.get("name","")
        label  = f"{ticker} {name}".strip()
        tf     = idea.get("time_horizon", idea.get("timeframe",""))
        c2     = idea.get("confidence", 0)
        ideas_html += f"""
        <tr>
            <td style="color:{color2};font-weight:bold">{arrow} {label}</td>
            <td>{idea.get('rationale','')}</td>
            <td>{tf}</td>
            <td>{c2*100:.0f}%</td>
        </tr>"""

    risks_html = ""
    for r in data.get("risks", []):
        if isinstance(r, dict):
            risks_html += f"<tr><td>{r.get('risk','')}</td><td>{r.get('severity','')}</td><td>{r.get('probability','')}</td></tr>"
        else:
            risks_html += f"<tr><td colspan='3'>{r}</td></tr>"

    tg = data.get("telegram_summary","").replace("\n","<br>")

    html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>원자재 리포트 {report_date}</title>
<style>
  body {{ font-family: 'Segoe UI', sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; max-width:960px; margin:0 auto; padding:24px; }}
  .card {{ background:#1e293b; border-radius:12px; padding:24px; margin-bottom:20px; border:1px solid #334155; }}
  h1 {{ margin:0 0 4px; font-size:1.6rem; }}
  h2 {{ color:#94a3b8; font-size:1rem; margin:0 0 16px; font-weight:400; }}
  h3 {{ color:#7dd3fc; border-bottom:1px solid #334155; padding-bottom:8px; margin-top:0; }}
  .badge {{ display:inline-block; padding:6px 16px; border-radius:999px; font-weight:700;
            font-size:1.1rem; color:#fff; background:{color}; margin-right:12px; }}
  .conf {{ color:#94a3b8; font-size:1rem; }}
  ul {{ margin:0; padding-left:20px; line-height:1.9; }}
  table {{ width:100%; border-collapse:collapse; font-size:0.92rem; }}
  th {{ padding:4px 10px; text-align:left; color:#64748b; font-weight:500; border-bottom:1px solid #334155; }}
  td {{ padding:8px 10px; border-bottom:1px solid #1e293b; vertical-align:middle; }}
  tr:last-child td {{ border-bottom:none; }}
  .tag {{ background:#0f172a; border:1px solid #475569; border-radius:4px;
          padding:2px 8px; font-size:0.8rem; font-weight:600; white-space:nowrap; }}
  .tg-box {{ background:#0f172a; border-radius:8px; padding:16px; line-height:1.8;
             white-space:pre-wrap; font-size:0.95rem; }}
  small {{ color:#64748b; }}
</style>
</head>
<body>

<div class="card">
  <h1>🛢️ 원자재 에이전트 리포트</h1>
  <h2>📅 {report_date} | DAILY</h2>
  <span class="badge">{sent.upper()}</span>
  <span class="conf">신뢰도 {conf*100:.0f}%</span>
</div>

{price_table_html}

<div class="card">
  <h3>📝 요약</h3>
  <ul>{summary_html}</ul>
</div>

{"" if not data.get("key_signals") else f'''
<div class="card">
  <h3>📡 핵심 시그널</h3>
  <table>{signals_html}</table>
</div>'''}

{"" if not data.get("investment_ideas") else f'''
<div class="card">
  <h3>💡 투자 아이디어</h3>
  <table>
    <tr style="color:#64748b"><th>종목</th><th>근거</th><th>기간</th><th>신뢰도</th></tr>
    {ideas_html}
  </table>
</div>'''}

{"" if not data.get("risks") else f'''
<div class="card">
  <h3>⚠️ 주요 리스크</h3>
  <table>
    <tr style="color:#64748b"><th>내용</th><th>심각도</th><th>확률</th></tr>
    {risks_html}
  </table>
</div>'''}

{"" if not tg else f'''
<div class="card">
  <h3>📱 텔레그램 요약</h3>
  <div class="tg-box">{tg}</div>
</div>'''}

</body>
</html>"""

    out = ROOT / "outputs" / "daily" / report_date / "commodities_report.html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date",  default=str(date.today()), help="날짜 (YYYY-MM-DD)")
    parser.add_argument("--agent", default="commodities",     help="에이전트 이름")
    parser.add_argument("--html",  action="store_true",       help="HTML로 보기 (브라우저 자동 오픈)")
    args = parser.parse_args()

    data = load_report(args.agent, args.date)

    if args.html:
        path = export_html(data, args.date)
        print(f"✅ HTML 생성: {path}")
        webbrowser.open(path.as_uri())
    else:
        print_report(data)
