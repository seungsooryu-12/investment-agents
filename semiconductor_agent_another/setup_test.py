"""
반도체 에이전트 — 단계별 설치/테스트 스크립트
각 단계를 하나씩 실행하며 확인합니다.

사용법:
  python setup_test.py step1    # Python 환경 확인
  python setup_test.py step2    # KRX API 시세 테스트
  python setup_test.py step3    # yfinance 글로벌 테스트
  python setup_test.py step4    # 텔레그램 발송 테스트
  python setup_test.py step5    # 전체 통합 테스트
  python setup_test.py all      # 전부 실행
"""

import sys
import os

def step1_python_env():
    """Step 1: Python 환경 + 패키지 확인"""
    print("=" * 50)
    print("Step 1: Python 환경 확인")
    print("=" * 50)

    print(f"\nPython 버전: {sys.version}")
    print(f"Python 경로: {sys.executable}")

    ver = sys.version_info
    if ver.major == 3 and ver.minor >= 13:
        print(f"\n⚠️  Python {ver.major}.{ver.minor}은 최신 버전이라")
        print("   일부 패키지(numpy 등)에서 호환 문제가 있을 수 있습니다.")
        print("   문제 발생 시 Python 3.11 또는 3.12 권장.\n")

    packages = {
        "httpx": "HTTP 클라이언트 (필수)",
        "bs4": "HTML 파싱 (필수)",
        "yfinance": "글로벌 벤치마크 (선택)",
        "anthropic": "Claude AI (선택)",
        "dotenv": "환경변수 (권장)",
        "fitz": "PDF 파싱 (선택)",
    }

    installed = []
    missing = []

    for pkg, desc in packages.items():
        try:
            mod = __import__(pkg)
            ver_str = getattr(mod, "__version__", "?")
            installed.append((pkg, desc, ver_str))
        except ImportError:
            missing.append((pkg, desc))

    print("\n✅ 설치됨:")
    for pkg, desc, ver in installed:
        print(f"   {pkg} ({ver}) — {desc}")

    if missing:
        print("\n❌ 미설치:")
        for pkg, desc in missing:
            pip_name = {
                "bs4": "beautifulsoup4",
                "dotenv": "python-dotenv",
                "fitz": "PyMuPDF",
            }.get(pkg, pkg)
            print(f"   {pkg} — {desc}")
            print(f"      → pip install {pip_name}")

        # 필수 패키지 한줄 설치 명령
        required_missing = [
            pkg for pkg, desc in missing
            if "필수" in desc
        ]
        if required_missing:
            pip_names = []
            for pkg in required_missing:
                pip_names.append({
                    "bs4": "beautifulsoup4",
                    "dotenv": "python-dotenv",
                    "fitz": "PyMuPDF",
                }.get(pkg, pkg))
            print(f"\n   💡 필수 패키지 한번에 설치:")
            print(f"      pip install {' '.join(pip_names)}")

    # .env 파일 확인
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        print(f"\n✅ .env 파일 있음: {env_path}")
        with open(env_path, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key = line.split("=")[0].strip()
                    val = line.split("=", 1)[1].strip()
                    masked = val[:8] + "..." if len(val) > 8 else val
                    has_value = "✅" if val and not val.startswith("여기에") and not val.startswith("your") else "❌ 미설정"
                    print(f"   {key} = {masked} {has_value}")
    else:
        print(f"\n⚠️  .env 파일 없음")
        print(f"   → copy .env.example .env 후 키 입력")

    return len(missing) == 0 or all("선택" in desc for _, desc in missing)


def step2_krx():
    """Step 2: KRX API로 국내 시세 가져오기"""
    print("\n" + "=" * 50)
    print("Step 2: 국내 시세 테스트 (KRX 직접 API)")
    print("=" * 50)

    try:
        import httpx
    except ImportError:
        print("\n❌ httpx 미설치")
        print("   pip install httpx")
        return False

    try:
        from crawler.krx_api import fetch_market_ohlcv, find_latest_trading_day
    except ImportError:
        print("\n❌ crawler/krx_api.py 파일이 없습니다")
        print("   최신 zip을 다시 받아주세요")
        return False

    # 최근 영업일 찾기
    print("\n최근 영업일 데이터 검색 중...")
    target_date = find_latest_trading_day()

    if not target_date:
        print("❌ 최근 7일간 데이터 없음 (연휴?)")
        return False

    ohlcv = fetch_market_ohlcv(target_date)
    if not ohlcv:
        print("❌ 시세 데이터 수집 실패")
        return False

    print(f"✅ {target_date} 데이터 수집 성공 (총 {len(ohlcv)}종목)")

    # 주요 종목 확인
    test_stocks = {
        "005930": "삼성전자",
        "000660": "SK하이닉스",
        "042700": "한미반도체",
        "036930": "주성엔지니어링",
    }

    print(f"\n{'종목':<14} {'종가':>10} {'등락률':>8} {'거래량':>12}")
    print("-" * 48)

    for code, name in test_stocks.items():
        if code in ohlcv:
            d = ohlcv[code]
            print(
                f"{name:<14} "
                f"{d['close']:>10,}원 "
                f"{d['change_pct']:>+7.2f}% "
                f"{d['volume']:>12,}"
            )
        else:
            print(f"{name:<14} ❌ 데이터 없음")

    print(f"\n✅ KRX API 정상 동작!")
    return True


def step3_yfinance():
    """Step 3: yfinance로 글로벌 벤치마크 가져오기"""
    print("\n" + "=" * 50)
    print("Step 3: 글로벌 벤치마크 테스트 (yfinance)")
    print("=" * 50)

    try:
        import yfinance as yf
    except ImportError:
        print("\n⚠️  yfinance 미설치 (선택사항)")
        print("   pip install yfinance")
        return False

    tickers = {
        "^SOX": "SOX (반도체지수)",
        "NVDA": "NVIDIA",
        "TSM": "TSMC",
        "ASML": "ASML",
        "KRW=X": "USD/KRW",
    }

    print(f"\n{'지표':<20} {'가격':>12} {'등락률':>8}")
    print("-" * 44)

    success = 0
    for ticker, name in tickers.items():
        try:
            t = yf.Ticker(ticker)
            hist = t.history(period="5d")
            if len(hist) >= 2:
                close = hist.iloc[-1]["Close"]
                prev = hist.iloc[-2]["Close"]
                chg = (close - prev) / prev * 100

                if "KRW" in ticker:
                    print(f"{name:<20} {close:>12,.1f} {chg:>+7.1f}%")
                elif close > 1000:
                    print(f"{name:<20} {close:>12,.1f} {chg:>+7.1f}%")
                else:
                    print(f"{name:<20} ${close:>11,.2f} {chg:>+7.1f}%")
                success += 1
            else:
                print(f"{name:<20} ⚠️  데이터 부족")
        except Exception as e:
            print(f"{name:<20} ❌ {e}")

    print(f"\n{'✅' if success >= 3 else '⚠️'} {success}/{len(tickers)}건 성공")
    return success >= 3


def step4_telegram():
    """Step 4: 텔레그램 발송 테스트"""
    print("\n" + "=" * 50)
    print("Step 4: 텔레그램 발송 테스트")
    print("=" * 50)

    # .env에서 키 로드
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
    except ImportError:
        pass

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

    if not bot_token or bot_token.startswith("여기에") or bot_token.startswith("your"):
        print("\n❌ TELEGRAM_BOT_TOKEN이 설정되지 않았습니다.")
        print("\n   텔레그램 봇 만드는 법:")
        print("   1. 텔레그램에서 @BotFather 검색")
        print("   2. /newbot 명령 → 봇 이름 입력")
        print("   3. 발급된 토큰을 .env에 저장")
        return False

    if not chat_id or chat_id.startswith("여기에") or chat_id.startswith("-100여기에"):
        print("\n❌ TELEGRAM_CHAT_ID가 설정되지 않았습니다.")
        print(f"\n   채팅 ID 확인 방법:")
        print(f"   1. 봇에게 아무 메시지 보내기")
        print(f"   2. 브라우저에서 열기:")
        print(f"      https://api.telegram.org/bot{bot_token}/getUpdates")
        print(f"   3. 'chat':{{\"id\": 숫자}} 부분을 .env에 저장")
        return False

    print(f"\n   봇 토큰: {bot_token[:15]}...")
    print(f"   채팅 ID: {chat_id}")

    # 실제 발송 테스트
    try:
        import httpx
    except ImportError:
        print("\n❌ httpx 미설치: pip install httpx")
        return False

    print("\n   테스트 메시지 발송 중...")
    test_msg = (
        "🔬 반도체 에이전트 테스트\n"
        "━━━━━━━━━━━━━\n"
        "텔레그램 연동 성공!\n"
        "이 메시지가 보이면 설정이 완료된 것입니다.\n"
        "━━━━━━━━━━━━━\n"
        "⚡ Semiconductor AI Agent"
    )

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    try:
        resp = httpx.post(url, json={
            "chat_id": chat_id,
            "text": test_msg,
            "disable_web_page_preview": True,
        }, timeout=10.0)

        result = resp.json()
        if result.get("ok"):
            print("   ✅ 텔레그램 발송 성공! 메시지를 확인하세요.")
            return True
        else:
            error = result.get("description", "알 수 없는 오류")
            print(f"   ❌ 발송 실패: {error}")

            if "chat not found" in error.lower():
                print("\n   💡 봇에게 먼저 메시지를 보내야 합니다!")
                print("   텔레그램에서 봇을 검색 → /start 전송 → 다시 실행")
            elif "unauthorized" in error.lower():
                print("\n   💡 봇 토큰이 잘못되었습니다. .env 확인!")
            return False

    except Exception as e:
        print(f"   ❌ 네트워크 오류: {e}")
        return False


def step5_integration():
    """Step 5: 전체 통합 테스트 (간단 버전)"""
    print("\n" + "=" * 50)
    print("Step 5: 통합 테스트 — 미니 레포트 생성")
    print("=" * 50)

    # KRX API로 시세
    print("\n[1/3] 국내 시세 수집...")
    krx_data = {}
    try:
        from crawler.krx_api import fetch_market_ohlcv, find_latest_trading_day

        target_date = find_latest_trading_day()
        if target_date:
            ohlcv = fetch_market_ohlcv(target_date)
            test_codes = ["005930", "000660", "042700", "036930", "240810"]
            for code in test_codes:
                if code in ohlcv:
                    d = ohlcv[code]
                    krx_data[code] = {
                        "close": d["close"],
                        "change_pct": d["change_pct"],
                        "volume": d["volume"],
                    }
            print(f"   ✅ {target_date} — {len(krx_data)}종목 수집")
        else:
            print("   ⚠️  최근 영업일 데이터 없음")

        if not krx_data:
            print("   ⚠️  국내 데이터 없음")
    except Exception as e:
        print(f"   ❌ KRX API 오류: {e}")

    # yfinance로 글로벌
    print("\n[2/3] 글로벌 벤치마크 수집...")
    global_data = {}
    try:
        import yfinance as yf
        for ticker, name in [("^SOX", "SOX"), ("NVDA", "NVIDIA"), ("KRW=X", "USD/KRW")]:
            try:
                hist = yf.Ticker(ticker).history(period="3d")
                if len(hist) >= 2:
                    close = hist.iloc[-1]["Close"]
                    prev = hist.iloc[-2]["Close"]
                    global_data[name] = {
                        "close": round(close, 2),
                        "change_pct": round((close - prev) / prev * 100, 1),
                    }
            except Exception:
                pass
        print(f"   ✅ {len(global_data)}건 수집")
    except ImportError:
        print("   ⚠️  yfinance 미설치")

    # 미니 레포트 생성
    print("\n[3/3] 미니 레포트 생성...")

    from datetime import date
    report_lines = [
        f"🔬 반도체 데일리 브리핑",
        f"{date.today().strftime('%Y.%m.%d')} | 테스트",
        f"{'━' * 28}",
    ]

    # 글로벌
    if global_data:
        report_lines.append("\n📊 글로벌 스냅샷")
        for name, d in global_data.items():
            if name == "USD/KRW":
                report_lines.append(f"  {name}: {d['close']:,.1f} ({d['change_pct']:+.1f}%)")
            else:
                report_lines.append(f"  {name}: {d['close']:,.2f} ({d['change_pct']:+.1f}%)")

    # 국내
    stock_names = {
        "005930": "삼성전자", "000660": "SK하이닉스",
        "042700": "한미반도체", "036930": "주성엔지니어링",
        "240810": "원익IPS",
    }
    if krx_data:
        report_lines.append(f"\n{'━' * 28}")
        report_lines.append("\n📈 주요 반도체 종목")
        for code, d in krx_data.items():
            name = stock_names.get(code, code)
            report_lines.append(
                f"  • {name} {d['close']:,}원 ({d['change_pct']:+.1f}%)"
            )

    report_lines.append(f"\n{'━' * 28}")
    report_lines.append("⚡ Semiconductor AI Agent (테스트)")

    report = "\n".join(report_lines)
    print("\n" + report)

    # 텔레그램 발송 시도
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
    except ImportError:
        pass

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

    if bot_token and chat_id and not bot_token.startswith("여기에"):
        print("\n📤 텔레그램 발송 중...")
        try:
            import httpx
            url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
            resp = httpx.post(url, json={
                "chat_id": chat_id,
                "text": report,
                "disable_web_page_preview": True,
            }, timeout=10.0)

            if resp.json().get("ok"):
                print("✅ 텔레그램 발송 성공! 확인하세요.")
            else:
                print(f"❌ 발송 실패: {resp.json().get('description', '?')}")
        except Exception as e:
            print(f"❌ 발송 오류: {e}")
    else:
        print("\n⚠️  텔레그램 미설정 — 콘솔 출력만")

    # 파일 저장
    from pathlib import Path
    report_dir = Path(__file__).parent / "reports"
    report_dir.mkdir(exist_ok=True)
    filepath = report_dir / f"test_{date.today().isoformat()}.txt"
    filepath.write_text(report, encoding="utf-8")
    print(f"\n📁 저장됨: {filepath}")

    return bool(krx_data or global_data)


# ──────────────────────────────────────────────
# 메인
# ──────────────────────────────────────────────
if __name__ == "__main__":
    steps = {
        "step1": ("Python 환경 확인", step1_python_env),
        "step2": ("국내 시세 테스트 (KRX API)", step2_krx),
        "step3": ("글로벌 벤치마크 테스트", step3_yfinance),
        "step4": ("텔레그램 발송 테스트", step4_telegram),
        "step5": ("통합 테스트", step5_integration),
    }

    if len(sys.argv) < 2:
        print("반도체 에이전트 — 단계별 설치/테스트\n")
        print("사용법: python setup_test.py [step]")
        print()
        for key, (desc, _) in steps.items():
            print(f"  python setup_test.py {key}    # {desc}")
        print(f"  python setup_test.py all      # 전부 실행")
        print()
        print("💡 step1부터 순서대로 실행하세요!")
        sys.exit(0)

    target = sys.argv[1].lower()

    if target == "all":
        for key, (desc, func) in steps.items():
            result = func()
            status = "✅ 통과" if result else "❌ 실패"
            print(f"\n{'─' * 50}")
            print(f"{key}: {desc} → {status}")
            print(f"{'─' * 50}")
        print("\n🏁 전체 테스트 완료")

    elif target in steps:
        desc, func = steps[target]
        result = func()
        status = "✅ 통과" if result else "❌ 실패"
        print(f"\n{'─' * 50}")
        print(f"{target}: {desc} → {status}")
        print(f"{'─' * 50}")

    else:
        print(f"❌ 알 수 없는 단계: {target}")
        print("   step1 ~ step5 또는 all 을 입력하세요.")
