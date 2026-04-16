"""
반도체 데일리 에이전트 - 메인 파이프라인
매일 실행: 데이터 수집 → DB 저장 → 레포트 생성 → 텔레그램 발송
"""

import asyncio
import os
import sys
import json
from datetime import date, datetime
from pathlib import Path

# 프로젝트 루트를 경로에 추가
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

# .env 파일 로드 (없어도 동작)
try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    print("✓ .env 파일 로드 완료")
except ImportError:
    print("⚠ python-dotenv 미설치 — 환경변수 직접 설정 필요 (pip install python-dotenv)")

# 의존성 체크
def _check_deps():
    missing = []
    for pkg, name, required in [
        ("httpx", "httpx (HTTP 클라이언트)", True),
        ("bs4", "beautifulsoup4 (HTML 파싱)", True),
        ("yfinance", "yfinance (글로벌 벤치마크)", False),
        ("fitz", "PyMuPDF (PDF 파싱)", False),
        ("anthropic", "anthropic (Claude AI)", False),
    ]:
        try:
            __import__(pkg)
        except ImportError:
            tag = "❌ 필수" if required else "⚠ 선택"
            missing.append((name, tag))
    if missing:
        print("\n📦 패키지 상태:")
        for name, tag in missing:
            print(f"  {tag}: pip install {name.split(' ')[0]}")
        req = [n for n, t in missing if "필수" in t]
        if req:
            print(f"\n  → 필수 패키지부터 설치하세요: pip install {' '.join(n.split(' ')[0] for n, t in missing if '필수' in t)}")
        print()
_check_deps()

from config.stock_master import (
    FIXED_THEMES, DYNAMIC_THEMES,
    get_all_stocks, find_themes_by_stock,
)
from crawler.naver_finance import (
    NaverFinanceCrawler,
    InvestorFlowCrawler,
    ThemeResult,
    format_full_report,
    format_theme_for_telegram,
)
from db.database import SemiconductorDB
from crawler.global_benchmark import (
    GlobalBenchmarkCrawler,
    GlobalSnapshot,
)
from crawler.academic_trend import (
    SemiTrendCrawler,
    TrendReport,
)
from crawler.research_report import (
    ResearchCollector,
    ResearchDigest,
)
from ai.claude_engine import (
    SemiconductorAI,
    AICommentary,
    CompanyAnalysis,
    theme_results_to_prompt_text,
    alerts_to_prompt_text,
    investor_data_to_prompt_text,
)


# ──────────────────────────────────────────────
# 설정
# ──────────────────────────────────────────────
DB_PATH = str(PROJECT_ROOT / "data" / "semiconductor.db")
PRICE_ALERT_THRESHOLD = 5.0  # ±5% 이상이면 이벤트 알림
ENABLE_AI = True  # Claude API 사용 여부 (False면 로컬 레포트만 생성)


# ──────────────────────────────────────────────
# Step 1: 데이터 수집
# ──────────────────────────────────────────────
async def collect_data(
    target_date: str | None = None,
) -> tuple[list[ThemeResult], dict, GlobalSnapshot | None, TrendReport | None, ResearchDigest | None]:
    """
    전체 데이터 수집: 국내 시세 + 수급 + 글로벌 벤치마크 + 학계동향 + 증권사 리서치
    반환: (테마별 결과, 수급 데이터, 글로벌 스냅샷, 동향 리포트, 리서치 다이제스트)
    """
    crawler = NaverFinanceCrawler(request_delay=0.3)

    all_themes = {**FIXED_THEMES, **DYNAMIC_THEMES}
    print(f"📡 데이터 수집 시작 (테마 {len(all_themes)}개)")

    # 시세 조회
    theme_results = await crawler.get_theme_data(all_themes, use_krx=True)
    print(f"✓ 시세 수집 완료: {sum(len(t.stocks) for t in theme_results)}건")

    # 수급 데이터 (KRX API)
    investor_data = {}
    all_codes = list(get_all_stocks().keys())
    investor_data = InvestorFlowCrawler.fetch_investor_flow(
        all_codes, target_date
    )
    print(f"✓ 수급 수집 완료: {len(investor_data)}건")

    # 글로벌 벤치마크 (yfinance)
    global_snapshot = None
    try:
        krx_prices = {}
        for theme in theme_results:
            for stock in theme.stocks:
                krx_prices[stock.code] = stock.price

        gb_crawler = GlobalBenchmarkCrawler(lookback_days=25)
        global_snapshot = gb_crawler.fetch_full_snapshot(
            krx_prices=krx_prices,
            include_global=True,
        )
    except ImportError:
        print("⚠ yfinance 미설치, 글로벌 벤치마크 건너뜀")
    except Exception as e:
        print(f"⚠ 글로벌 벤치마크 수집 실패: {e}")

    # 학계/산업 동향
    trend_report = None
    try:
        trend_crawler = SemiTrendCrawler(
            arxiv_max_per_query=10,
            days_back=7,
            min_relevance=10.0,
        )
        trend_report = await trend_crawler.fetch_all()
    except Exception as e:
        print(f"⚠ 학계/산업 동향 수집 실패: {e}")

    # 증권사 리서치 리포트
    research_digest = None
    try:
        research_collector = ResearchCollector(
            days_back=3,
            download_pdfs=True,
            parse_pdfs=True,
            pdf_save_dir=str(PROJECT_ROOT / "data" / "pdfs"),
            semi_only=True,
        )
        research_digest = await research_collector.collect_all()
    except Exception as e:
        print(f"⚠ 증권사 리서치 수집 실패: {e}")

    return theme_results, investor_data, global_snapshot, trend_report, research_digest


# ──────────────────────────────────────────────
# Step 2: DB 저장
# ──────────────────────────────────────────────
def save_to_db(
    db: SemiconductorDB,
    theme_results: list[ThemeResult],
    investor_data: dict,
    trade_date: str,
):
    """수집 데이터 → DB 저장"""

    # 종목 마스터 동기화
    all_themes = {**FIXED_THEMES, **DYNAMIC_THEMES}
    db.sync_stock_master(all_themes)

    # 일별 시세 저장
    price_records = []
    for theme in theme_results:
        for stock in theme.stocks:
            inv = investor_data.get(stock.code, {})
            price_records.append({
                "code": stock.code,
                "trade_date": trade_date,
                "open_price": stock.open_price,
                "high": stock.high,
                "low": stock.low,
                "close": stock.price,
                "volume": stock.volume,
                "change_val": stock.change,
                "change_pct": stock.change_pct,
                "market_cap": stock.market_cap,
                "foreign_net": inv.get("foreign_net"),
                "inst_net": inv.get("inst_net"),
            })

    # 중복 제거 (같은 종목이 여러 테마에 포함)
    seen = set()
    unique_records = []
    for rec in price_records:
        if rec["code"] not in seen:
            seen.add(rec["code"])
            unique_records.append(rec)

    db.save_daily_prices(unique_records)

    # 테마별 집계 저장
    theme_records = []
    for theme in theme_results:
        theme_records.append({
            "theme_name": theme.theme_name,
            "trade_date": trade_date,
            "avg_change": theme.avg_change_pct,
            "top_gainer": theme.top_gainer.code if theme.top_gainer else None,
            "top_loser": theme.top_loser.code if theme.top_loser else None,
            "stock_count": len(theme.stocks),
            "is_trending": 1 if theme.is_trending else 0,
        })
    db.save_theme_daily(theme_records)

    # 급등락 이벤트 자동 등록
    alerts = db.get_price_alerts(trade_date, PRICE_ALERT_THRESHOLD)
    for alert in alerts:
        db.add_event(
            event_type="price_alert",
            title=f"{alert['name']} {alert['change_pct']:+.1f}% 급변동",
            content=f"종가 {alert['close']:,}원, 등락률 {alert['change_pct']:+.1f}%",
            stock_code=alert["code"],
            source="auto_detect",
            event_date=trade_date,
        )

    print(f"✓ DB 저장 완료 (시세 {len(unique_records)}건, 테마 {len(theme_records)}건)")


# ──────────────────────────────────────────────
# Step 3: 레포트 생성 (Claude API 연동 전 로컬 버전)
# ──────────────────────────────────────────────
def generate_local_report(
    db: SemiconductorDB,
    theme_results: list[ThemeResult],
    trade_date: str,
) -> tuple[str, str]:
    """
    로컬 레포트 생성 (Claude API 없이도 동작하는 기본 버전)
    반환: (전체 레포트, 텔레그램 요약)
    """

    report_date = datetime.strptime(trade_date, "%Y-%m-%d").strftime("%Y.%m.%d")

    # ── 텔레그램 전문 ──
    full_report = format_full_report(theme_results, report_date)

    # ── 요약본 (텔레그램용, 상위 5개 테마만) ──
    summary_lines = [
        f"🔬 반도체 브리핑 {report_date}",
        f"{'━' * 24}",
    ]

    # 트렌딩 테마 하이라이트
    trending = [t for t in theme_results if t.is_trending]
    if trending:
        summary_lines.append(f"🔥 트렌딩: {', '.join(t.theme_name for t in trending)}")
        summary_lines.append("")

    # 상위 5개 테마
    for theme in theme_results[:5]:
        direction = "📈" if theme.avg_change_pct > 0 else "📉"
        summary_lines.append(
            f"{direction} {theme.theme_name} {theme.avg_change_pct:+.1f}%"
        )
        if theme.top_gainer:
            summary_lines.append(
                f"   ↑ {theme.top_gainer.name} {theme.top_gainer.change_pct:+.1f}%"
            )

    # 급등락 알림
    alerts = db.get_price_alerts(trade_date, PRICE_ALERT_THRESHOLD)
    if alerts:
        summary_lines.append(f"\n⚡ 급변동 {len(alerts)}건")
        for a in alerts[:3]:
            summary_lines.append(f"  • {a['name']} {a['change_pct']:+.1f}%")

    summary_lines.append(f"\n{'━' * 24}")
    summary_lines.append("📋 전문은 채널에서 확인")

    summary = "\n".join(summary_lines)

    return full_report, summary


# ──────────────────────────────────────────────
# Step 3b: AI 통합 레포트 생성
# ──────────────────────────────────────────────
def generate_enhanced_report(
    db: SemiconductorDB,
    theme_results: list[ThemeResult],
    trade_date: str,
    ai_commentary: "AICommentary | None" = None,
    company_analyses: "list[CompanyAnalysis] | None" = None,
    global_snapshot: "GlobalSnapshot | None" = None,
    trend_report: "TrendReport | None" = None,
    research_digest: "ResearchDigest | None" = None,
) -> tuple[str, str]:
    """
    AI 분석이 통합된 최종 레포트 생성
    AI 분석이 없으면 로컬 레포트로 폴백
    """
    report_date = datetime.strptime(trade_date, "%Y-%m-%d").strftime("%Y.%m.%d")

    sections = []

    # ── 헤더 ──
    sections.append(
        f"🔬 반도체 데일리 브리핑\n"
        f"{report_date} | AI Agent\n"
        f"{'━' * 28}"
    )

    # ── Section A: 글로벌 스냅샷 ──
    if global_snapshot:
        sections.append(f"\n{global_snapshot.to_telegram()}")
        sections.append(f"\n{'━' * 28}")

    # ── Section B: 테마별 등락률 ──
    trending = [t for t in theme_results if t.is_trending]
    non_trending = [t for t in theme_results if not t.is_trending]

    if theme_results:
        sections.append("\n📈 테마별 등락 현황")
        for theme in trending + non_trending[:7]:
            flag = " 🔥" if theme.is_trending else ""
            direction = "📈" if theme.avg_change_pct > 0 else "📉" if theme.avg_change_pct < 0 else "➡️"
            sections.append(f"\n{direction} [{theme.theme_name}] {theme.avg_change_pct:+.1f}%{flag}")
            for stock in theme.stocks:
                sign = "+" if stock.change_pct > 0 else ""
                vol = f"{stock.volume:,}" if stock.volume else "-"
                sections.append(
                    f"  • {stock.name} {stock.price:,}원 ({sign}{stock.change_pct:.1f}%) vol:{vol}"
                )
    else:
        sections.append("\n⚠ 국내 시세 미수집 (네트워크 확인)")

    # ── Section B: 이벤트 기업 분석 (AI) ──
    if company_analyses:
        sections.append(f"\n{'━' * 28}")
        sections.append("\n🔔 이벤트 기업 심층분석")
        for analysis in company_analyses:
            sections.append(f"\n{analysis.to_telegram()}")

    # ── Section C: 수급 동향 ──
    alerts = db.get_price_alerts(trade_date, PRICE_ALERT_THRESHOLD)
    if alerts:
        sections.append(f"\n{'━' * 28}")
        sections.append(f"\n⚡ 급변동 종목 ({len(alerts)}건)")
        for a in alerts:
            sections.append(
                f"  • {a['name']} {a.get('close', 0):,}원 ({a.get('change_pct', 0):+.1f}%)"
            )

    # ── Section D: 증권사 리서치 ──
    if research_digest and research_digest.reports:
        sections.append(f"\n{'━' * 28}")
        sections.append(f"\n{research_digest.to_telegram(max_reports=3)}")

    # ── Section E: 학계/산업 동향 ──
    if trend_report and trend_report.papers:
        sections.append(f"\n{'━' * 28}")
        sections.append(f"\n{trend_report.to_telegram()}")

    # ── Section F: AI 코멘터리 ──
    if ai_commentary and ai_commentary.market_summary:
        sections.append(f"\n{'━' * 28}")
        sections.append(f"\n{ai_commentary.to_telegram()}")
    else:
        # AI 없을 때 간단한 로컬 코멘터리
        sections.append(f"\n{'━' * 28}")
        sections.append("\n💬 시장 요약")
        if trending:
            sections.append(
                f"트렌딩 테마: {', '.join(t.theme_name for t in trending)}"
            )
        top3 = sorted(theme_results, key=lambda t: t.avg_change_pct, reverse=True)[:3]
        sections.append(
            f"강세: {', '.join(f'{t.theme_name}({t.avg_change_pct:+.1f}%)' for t in top3)}"
        )

    # ── 푸터 ──
    sections.append(f"\n{'━' * 28}")
    sections.append(f"⚡ Semiconductor AI Agent")

    full_report = "\n".join(sections)

    # ── 요약본 (텔레그램용) ──
    summary_lines = [
        f"🔬 반도체 브리핑 {report_date}",
        f"{'━' * 24}",
    ]

    # 글로벌 핵심 지표 (요약본)
    if global_snapshot:
        gs_parts = []
        if global_snapshot.sox:
            s = global_snapshot.sox
            gs_parts.append(f"SOX {s.close:,.0f}({s.change_pct:+.1f}%)")
        for m in global_snapshot.macro:
            if "KRW" in m.ticker:
                gs_parts.append(f"환율 {m.close:,.0f}")
        if gs_parts:
            summary_lines.append(" | ".join(gs_parts))
            summary_lines.append("")

    if trending:
        summary_lines.append(f"🔥 트렌딩: {', '.join(t.theme_name for t in trending)}")
        summary_lines.append("")

    for theme in theme_results[:5]:
        direction = "📈" if theme.avg_change_pct > 0 else "📉"
        summary_lines.append(f"{direction} {theme.theme_name} {theme.avg_change_pct:+.1f}%")
        if theme.top_gainer:
            summary_lines.append(f"   ↑ {theme.top_gainer.name} {theme.top_gainer.change_pct:+.1f}%")

    if ai_commentary and ai_commentary.watch_points:
        summary_lines.append("")
        summary_lines.append("🎯 관전 포인트")
        for point in ai_commentary.watch_points[:2]:
            summary_lines.append(f"  • {point}")

    if company_analyses:
        summary_lines.append(f"\n🔔 기업분석 {len(company_analyses)}건")
        for ca in company_analyses[:2]:
            summary_lines.append(f"  • {ca.stock_name}: {ca.event_summary[:40]}...")

    if research_digest and research_digest.target_changes:
        tc = research_digest.target_changes
        summary_lines.append(f"\n🎯 목표주가 변경 {len(tc)}건")
        for r in tc[:2]:
            direction = "⬆️" if r.target_price > r.prev_target_price else "⬇️"
            summary_lines.append(
                f"  {direction} {r.stock_name} {r.target_change_pct:+.1f}% [{r.broker}]"
            )

    if trend_report and trend_report.papers:
        top_paper = trend_report.get_top_papers(1)
        if top_paper:
            summary_lines.append(f"\n📚 학계동향: {top_paper[0].title[:50]}...")

    summary_lines.append(f"\n{'━' * 24}")
    summary_lines.append("📋 전문은 채널에서 확인")

    summary = "\n".join(summary_lines)

    return full_report, summary


# ──────────────────────────────────────────────
# Step 4: 텔레그램 발송
# ──────────────────────────────────────────────
async def send_telegram(
    bot_token: str,
    chat_id: str,
    message: str,
    parse_mode: str = "HTML",
):
    """텔레그램 메시지 발송"""
    import httpx

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    # 텔레그램 메시지 최대 4096자 → 초과 시 분할
    MAX_LEN = 4000
    messages = []
    if len(message) > MAX_LEN:
        # 줄 단위로 분할
        lines = message.split("\n")
        chunk = ""
        for line in lines:
            if len(chunk) + len(line) + 1 > MAX_LEN:
                messages.append(chunk)
                chunk = line + "\n"
            else:
                chunk += line + "\n"
        if chunk:
            messages.append(chunk)
    else:
        messages = [message]

    async with httpx.AsyncClient() as client:
        for i, msg in enumerate(messages):
            resp = await client.post(url, json={
                "chat_id": chat_id,
                "text": msg,
                "parse_mode": parse_mode,
                "disable_web_page_preview": True,
            })

            if resp.status_code == 200:
                print(f"✓ 텔레그램 발송 완료 ({i+1}/{len(messages)})")
            else:
                print(f"✗ 텔레그램 발송 실패: {resp.status_code} {resp.text}")

            if i < len(messages) - 1:
                await asyncio.sleep(1)  # 분할 발송 간 딜레이


# ──────────────────────────────────────────────
# 메인 파이프라인
# ──────────────────────────────────────────────
async def run_daily_pipeline(
    target_date: str | None = None,
    send_telegram_msg: bool = False,
    bot_token: str = "",
    chat_id: str = "",
):
    """
    데일리 파이프라인 실행
    1. 데이터 수집
    2. DB 저장
    3. 레포트 생성
    4. (선택) 텔레그램 발송
    """
    trade_date = target_date or date.today().isoformat()
    print(f"\n{'='*50}")
    print(f"🚀 반도체 데일리 에이전트 | {trade_date}")
    print(f"{'='*50}\n")

    # DB 초기화
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    db = SemiconductorDB(DB_PATH)

    # 1. 데이터 수집
    theme_results, investor_data, global_snapshot, trend_report, research_digest = await collect_data(
        target_date=target_date.replace("-", "") if target_date else None,
    )

    if not theme_results and not global_snapshot and not trend_report and not research_digest:
        print("⚠ 수집된 데이터가 전혀 없음 (네트워크 문제 또는 공휴일)")
        return

    if not theme_results:
        print("⚠ 국내 시세 수집 실패 — 글로벌/학계/리서치 데이터만으로 레포트 생성")
        print("  💡 KRX API 연결 확인 (httpx 필요)")

    # 2. DB 저장 (국내 데이터가 있을 때만)
    if theme_results:
        save_to_db(db, theme_results, investor_data, trade_date)

    # 2b. 글로벌 벤치마크 DB 저장
    if global_snapshot:
        try:
            sox_close = global_snapshot.sox.close if global_snapshot.sox else None
            sox_change = global_snapshot.sox.change_pct if global_snapshot.sox else None
            usd_krw = next(
                (m.close for m in global_snapshot.macro if "KRW" in m.ticker), None
            )
            wti = next(
                (m.close for m in global_snapshot.macro if "CL" in m.ticker), None
            )
            us10y = next(
                (m.close for m in global_snapshot.macro if "TNX" in m.ticker), None
            )
            db_record = global_snapshot.to_db_record(trade_date)
            db.save_global_benchmark(
                trade_date=trade_date,
                sox_close=sox_close,
                sox_change=sox_change,
                usd_krw=usd_krw,
                wti=wti,
                us10y=us10y,
                snapshot_json=db_record.get("snapshot_json", "{}"),
            )
            print(f"✓ 글로벌 벤치마크 DB 저장 완료")
        except Exception as e:
            print(f"⚠ 글로벌 벤치마크 DB 저장 실패: {e}")

    # 3. AI 분석 (Claude API)
    ai_commentary = None
    company_analyses = []

    if ENABLE_AI:
        try:
            ai = SemiconductorAI()  # .env 또는 환경변수에서 API 키 로드

            # 3-1. 프롬프트용 데이터 준비
            theme_text = theme_results_to_prompt_text(theme_results)
            alerts = db.get_price_alerts(trade_date, PRICE_ALERT_THRESHOLD)
            alert_text = alerts_to_prompt_text(alerts)
            stock_names = get_all_stocks()
            investor_text = investor_data_to_prompt_text(investor_data, stock_names)

            # 3-2. AI 코멘터리 생성 (글로벌 + 학계동향 + 리서치 컨텍스트 포함)
            context_parts = []
            if global_snapshot:
                context_parts.append(global_snapshot.to_prompt_text())
            if trend_report and trend_report.papers:
                context_parts.append(trend_report.to_prompt_text())
            if research_digest and research_digest.reports:
                context_parts.append(research_digest.to_prompt_text())

            ai_commentary = ai.generate_commentary(
                theme_data=theme_text,
                alert_data=alert_text,
                investor_data=investor_text,
                news_context="\n\n".join(context_parts) if context_parts else "추가 컨텍스트 없음",
            )
            print(f"✓ AI 코멘터리 생성 완료")

            # 3-3. 급변동 기업 이벤트 분석
            if alerts:
                companies_to_analyze = []
                for alert in alerts[:5]:  # 최대 5개
                    themes = alert.get("themes", "[]")
                    if isinstance(themes, str):
                        import json as _json
                        themes = _json.loads(themes)

                    price_info = (
                        f"종가 {alert.get('close', 0):,}원, "
                        f"등락률 {alert.get('change_pct', 0):+.1f}%, "
                        f"거래량 {alert.get('volume', 0):,}"
                    )

                    companies_to_analyze.append({
                        "code": alert["code"],
                        "name": alert["name"],
                        "event": f"전일 {alert.get('change_pct', 0):+.1f}% 급변동",
                        "price_data": price_info,
                        "context": f"소속 테마: {', '.join(themes)}" if themes else "",
                    })

                if companies_to_analyze:
                    company_analyses = ai.analyze_companies_batch(companies_to_analyze)
                    print(f"✓ 기업 분석 {len(company_analyses)}건 완료")

            print(f"📡 {ai.get_usage_report()}")

        except Exception as e:
            print(f"⚠ AI 분석 건너뜀: {e}")
            print("  (ANTHROPIC_API_KEY 설정 확인 → .env 파일)")

    # 3b. 리서치 리포트 이벤트 DB 저장
    if research_digest:
        for report in research_digest.reports:
            if report.target_changed or report.opinion_changed:
                ev = report.to_event_dict()
                db.add_event(**ev)

    # 4. 레포트 생성 (로컬 + AI 통합)
    full_report, summary = generate_enhanced_report(
        db=db,
        theme_results=theme_results,
        trade_date=trade_date,
        ai_commentary=ai_commentary,
        company_analyses=company_analyses,
        global_snapshot=global_snapshot,
        trend_report=trend_report,
        research_digest=research_digest,
    )

    # 레포트 DB 저장
    db.save_report(
        report_date=trade_date,
        content=full_report,
        summary=summary,
        metadata={
            "themes_count": len(theme_results),
            "stocks_count": sum(len(t.stocks) for t in theme_results),
            "trending_themes": [t.theme_name for t in theme_results if t.is_trending],
            "ai_enabled": ai_commentary is not None,
            "company_analyses_count": len(company_analyses),
            "generated_at": datetime.now().isoformat(),
        },
    )

    # 레포트 파일 저장
    report_dir = PROJECT_ROOT / "reports"
    report_dir.mkdir(exist_ok=True)
    report_file = report_dir / f"daily_{trade_date}.txt"
    report_file.write_text(full_report, encoding="utf-8")
    print(f"✓ 레포트 저장: {report_file}")

    # 4. 텔레그램 발송
    if send_telegram_msg and bot_token and chat_id:
        print("\n📤 텔레그램 발송 중...")
        await send_telegram(bot_token, chat_id, full_report, parse_mode="")
    else:
        print("\n📋 텔레그램 발송 건너뜀 (설정 필요)")

    # 결과 출력
    print(f"\n{'='*50}")
    print("📊 실행 결과 요약")
    print(f"{'='*50}")
    stats = db.get_stats()
    print(f"  총 종목: {stats['stocks']}개")
    print(f"  시세 레코드: {stats['daily_prices']}건")
    print(f"  최신 데이터: {stats['latest_date']}")

    trending = [t for t in theme_results if t.is_trending]
    if trending:
        print(f"  🔥 트렌딩: {', '.join(t.theme_name for t in trending)}")

    print(f"\n{'='*50}")
    print("✅ 데일리 파이프라인 완료")
    print(f"{'='*50}\n")

    # 레포트 미리보기
    print("\n─── 텔레그램 미리보기 ───\n")
    print(summary)

    return full_report, summary


# ──────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="반도체 데일리 에이전트")
    parser.add_argument("--date", type=str, help="조회일 (YYYY-MM-DD)", default=None)
    parser.add_argument("--telegram", action="store_true", help="텔레그램 발송 여부")
    parser.add_argument("--token", type=str, help="텔레그램 봇 토큰",
                        default=os.environ.get("TELEGRAM_BOT_TOKEN", ""))
    parser.add_argument("--chat-id", type=str, help="텔레그램 채팅 ID",
                        default=os.environ.get("TELEGRAM_CHAT_ID", ""))
    parser.add_argument("--no-ai", action="store_true", help="AI 분석 비활성화")

    args = parser.parse_args()

    if args.no_ai:
        ENABLE_AI = False

    # .env에 텔레그램 키가 있고 --telegram 플래그 없어도 자동 판단
    has_telegram = bool(args.token and args.chat_id)

    asyncio.run(run_daily_pipeline(
        target_date=args.date,
        send_telegram_msg=args.telegram or has_telegram,
        bot_token=args.token,
        chat_id=args.chat_id,
    ))
