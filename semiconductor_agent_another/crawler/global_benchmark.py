"""
글로벌 반도체 벤치마크 크롤러
- 필라델피아 반도체 지수 (SOX)
- 삼성전자 / SK하이닉스 ADR (괴리율 계산)
- 글로벌 주요 반도체 업체 시세
- 환율 (USD/KRW) / 유가 (WTI)
- 이동평균 대비 위치 분석
"""

import json
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from typing import Optional

try:
    import yfinance as yf
    HAS_YFINANCE = True
except ImportError:
    HAS_YFINANCE = False

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────
@dataclass
class GlobalQuote:
    """글로벌 종목/지수 시세"""
    ticker: str
    name: str
    close: float
    change: float              # 전일 대비 변동
    change_pct: float          # 등락률 (%)
    high: Optional[float] = None
    low: Optional[float] = None
    volume: Optional[int] = None
    ma5: Optional[float] = None     # 5일 이동평균
    ma20: Optional[float] = None    # 20일 이동평균
    ma5_gap: Optional[float] = None   # MA5 대비 괴리율 (%)
    ma20_gap: Optional[float] = None  # MA20 대비 괴리율 (%)
    category: str = ""         # index / stock / fx / commodity
    fetched_at: str = ""

    def __post_init__(self):
        if not self.fetched_at:
            self.fetched_at = datetime.now().isoformat()

    @property
    def direction_emoji(self) -> str:
        if self.change_pct >= 2.0:
            return "🔴"
        elif self.change_pct > 0:
            return "🟢"
        elif self.change_pct <= -2.0:
            return "🔵"
        elif self.change_pct < 0:
            return "⚪"
        return "⬜"

    @property
    def arrow(self) -> str:
        return "▲" if self.change_pct > 0 else "▼" if self.change_pct < 0 else "━"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ADRSpread:
    """ADR 괴리율 데이터"""
    stock_name: str
    adr_ticker: str
    adr_price_usd: float       # ADR 가격 (USD)
    krw_price: int             # 국내 종가 (KRW)
    exchange_rate: float       # USD/KRW 환율
    adr_converted_krw: float   # ADR → 원화 환산
    spread_pct: float          # 괴리율 (%)
    direction: str             # premium / discount / neutral

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GlobalSnapshot:
    """글로벌 벤치마크 전체 스냅샷"""
    sox: Optional[GlobalQuote] = None
    adr_spreads: list[ADRSpread] = field(default_factory=list)
    global_stocks: list[GlobalQuote] = field(default_factory=list)
    macro: list[GlobalQuote] = field(default_factory=list)  # 환율, 유가
    snapshot_time: str = ""

    def __post_init__(self):
        if not self.snapshot_time:
            self.snapshot_time = datetime.now().isoformat()

    def to_telegram(self) -> str:
        """텔레그램 포맷 변환"""
        lines = ["📊 글로벌 반도체 스냅샷", f"{'─' * 26}"]

        # SOX 지수
        if self.sox:
            s = self.sox
            ma_info = ""
            if s.ma5_gap is not None:
                ma_info = f" | MA5 {s.ma5_gap:+.1f}%"
            if s.ma20_gap is not None:
                ma_info += f" MA20 {s.ma20_gap:+.1f}%"
            lines.append(
                f"\n{s.direction_emoji} SOX {s.close:,.1f} "
                f"({s.change_pct:+.1f}%){ma_info}"
            )

        # ADR 괴리율
        if self.adr_spreads:
            lines.append("")
            for adr in self.adr_spreads:
                spread_emoji = "📈" if adr.spread_pct > 0 else "📉"
                lines.append(
                    f"  {adr.stock_name} ADR ${adr.adr_price_usd:.2f} "
                    f"→ {adr.adr_converted_krw:,.0f}원 "
                    f"(괴리 {spread_emoji}{adr.spread_pct:+.1f}%)"
                )

        # 글로벌 주요 업체
        if self.global_stocks:
            lines.append(f"\n🌐 글로벌 주요 업체")

            # 카테고리별 그룹핑
            for stock in self.global_stocks:
                sign = "+" if stock.change_pct > 0 else ""
                lines.append(
                    f"  {stock.direction_emoji} {stock.name} "
                    f"${stock.close:,.2f} ({sign}{stock.change_pct:.1f}%)"
                )

        # 매크로 지표
        if self.macro:
            lines.append(f"\n💱 매크로")
            for m in self.macro:
                if "KRW" in m.ticker:
                    lines.append(
                        f"  USD/KRW {m.close:,.1f} ({m.change_pct:+.1f}%)"
                    )
                elif "CL" in m.ticker or "WTI" in m.ticker:
                    lines.append(
                        f"  WTI ${m.close:.2f} ({m.change_pct:+.1f}%)"
                    )
                elif "US10Y" in m.name or "TNX" in m.ticker:
                    lines.append(
                        f"  미국 10Y 금리 {m.close:.2f}% ({m.change_pct:+.2f}%p)"
                    )
                else:
                    lines.append(
                        f"  {m.name} {m.close:,.2f} ({m.change_pct:+.1f}%)"
                    )

        return "\n".join(lines)

    def to_prompt_text(self) -> str:
        """Claude 프롬프트용 텍스트"""
        lines = ["[글로벌 벤치마크]"]

        if self.sox:
            s = self.sox
            lines.append(
                f"SOX: {s.close:,.1f} ({s.change_pct:+.1f}%), "
                f"MA5 대비 {s.ma5_gap:+.1f}%, MA20 대비 {s.ma20_gap:+.1f}%"
            )

        for adr in self.adr_spreads:
            lines.append(
                f"{adr.stock_name} ADR: ${adr.adr_price_usd:.2f}, "
                f"괴리율 {adr.spread_pct:+.1f}% ({adr.direction})"
            )

        for stock in self.global_stocks:
            lines.append(f"{stock.name}: ${stock.close:,.2f} ({stock.change_pct:+.1f}%)")

        for m in self.macro:
            lines.append(f"{m.name}: {m.close:,.2f} ({m.change_pct:+.1f}%)")

        return "\n".join(lines)

    def to_db_record(self, trade_date: str) -> dict:
        """DB 저장용 딕셔너리"""
        return {
            "trade_date": trade_date,
            "sox_close": self.sox.close if self.sox else None,
            "sox_change_pct": self.sox.change_pct if self.sox else None,
            "usd_krw": next(
                (m.close for m in self.macro if "KRW" in m.ticker), None
            ),
            "wti": next(
                (m.close for m in self.macro if "CL" in m.ticker), None
            ),
            "snapshot_json": json.dumps(
                {
                    "sox": self.sox.to_dict() if self.sox else None,
                    "adr": [a.to_dict() for a in self.adr_spreads],
                    "global": [s.to_dict() for s in self.global_stocks],
                    "macro": [m.to_dict() for m in self.macro],
                },
                ensure_ascii=False,
            ),
        }


# ──────────────────────────────────────────────
# 티커 정의
# ──────────────────────────────────────────────

# SOX 지수
SOX_TICKER = "^SOX"

# 글로벌 반도체 주요 업체
GLOBAL_SEMIS: dict[str, str] = {
    "TSM":  "TSMC",
    "NVDA": "NVIDIA",
    "ASML": "ASML",
    "AMAT": "Applied Materials",
    "LRCX": "Lam Research",
    "KLAC": "KLA Corp",
    "MU":   "Micron",
    "INTC": "Intel",
    "AMD":  "AMD",
    "AVGO": "Broadcom",
    "QCOM": "Qualcomm",
    "MRVL": "Marvell",
    "ON":   "ON Semi",
    "TXN":  "Texas Instruments",
}

# ADR 티커 → 국내 종목 매핑
ADR_MAPPING: dict[str, dict] = {
    "SSNLF": {
        "name": "삼성전자",
        "krx_code": "005930",
        "adr_ratio": 1,   # 1 ADR = 원주 몇 주 (OTC라서 1:1 근사)
    },
    # SK하이닉스는 공식 ADR 없음 → HXSCL(OTC)이나 유동성 낮음
    # 대신 pykrx에서 국내가 직접 비교
}

# 매크로 지표
MACRO_TICKERS: dict[str, str] = {
    "KRW=X":  "USD/KRW",
    "CL=F":   "WTI 원유",
    "^TNX":   "미국 10Y 금리",
}


# ──────────────────────────────────────────────
# 크롤러 본체
# ──────────────────────────────────────────────
class GlobalBenchmarkCrawler:
    """글로벌 벤치마크 데이터 크롤러"""

    def __init__(self, lookback_days: int = 30):
        """
        lookback_days: 이동평균 계산을 위한 과거 데이터 기간
        """
        if not HAS_YFINANCE:
            raise ImportError("yfinance 패키지가 필요합니다: pip install yfinance")
        self.lookback_days = lookback_days

    def _fetch_quote(
        self,
        ticker: str,
        name: str,
        category: str = "stock",
    ) -> Optional[GlobalQuote]:
        """단일 티커 시세 조회 + 이동평균 계산"""
        try:
            end_date = date.today() + timedelta(days=1)
            start_date = end_date - timedelta(days=self.lookback_days + 10)

            tk = yf.Ticker(ticker)
            hist = tk.history(start=start_date.isoformat(), end=end_date.isoformat())

            if hist.empty or len(hist) < 2:
                print(f"  ⚠ {ticker} ({name}): 데이터 부족")
                return None

            latest = hist.iloc[-1]
            prev = hist.iloc[-2]

            close = float(latest["Close"])
            prev_close = float(prev["Close"])
            change = close - prev_close
            change_pct = (change / prev_close * 100) if prev_close else 0.0

            # 이동평균 계산
            ma5 = float(hist["Close"].tail(5).mean()) if len(hist) >= 5 else None
            ma20 = float(hist["Close"].tail(20).mean()) if len(hist) >= 20 else None
            ma5_gap = ((close - ma5) / ma5 * 100) if ma5 else None
            ma20_gap = ((close - ma20) / ma20 * 100) if ma20 else None

            return GlobalQuote(
                ticker=ticker,
                name=name,
                close=round(close, 4),
                change=round(change, 4),
                change_pct=round(change_pct, 2),
                high=round(float(latest["High"]), 4) if "High" in latest else None,
                low=round(float(latest["Low"]), 4) if "Low" in latest else None,
                volume=int(latest["Volume"]) if "Volume" in latest and latest["Volume"] > 0 else None,
                ma5=round(ma5, 4) if ma5 else None,
                ma20=round(ma20, 4) if ma20 else None,
                ma5_gap=round(ma5_gap, 2) if ma5_gap is not None else None,
                ma20_gap=round(ma20_gap, 2) if ma20_gap is not None else None,
                category=category,
            )

        except Exception as e:
            print(f"  ✗ {ticker} ({name}) 조회 실패: {e}")
            return None

    # ──────────────────────────────────────────
    # SOX 지수
    # ──────────────────────────────────────────
    def fetch_sox(self) -> Optional[GlobalQuote]:
        """필라델피아 반도체 지수 조회"""
        print("📊 SOX 지수 조회 중...")
        return self._fetch_quote(SOX_TICKER, "SOX (반도체지수)", category="index")

    # ──────────────────────────────────────────
    # 글로벌 반도체 업체
    # ──────────────────────────────────────────
    def fetch_global_semis(
        self,
        tickers: dict[str, str] | None = None,
    ) -> list[GlobalQuote]:
        """글로벌 반도체 주요 업체 시세 일괄 조회"""
        target = tickers or GLOBAL_SEMIS
        print(f"🌐 글로벌 반도체 {len(target)}개 업체 조회 중...")

        results = []
        for ticker, name in target.items():
            quote = self._fetch_quote(ticker, name, category="stock")
            if quote:
                results.append(quote)

        # 등락률 기준 정렬
        results.sort(key=lambda q: q.change_pct, reverse=True)
        return results

    # ──────────────────────────────────────────
    # ADR 괴리율
    # ──────────────────────────────────────────
    def fetch_adr_spreads(
        self,
        krx_prices: dict[str, int] | None = None,
    ) -> list[ADRSpread]:
        """
        ADR 괴리율 계산
        krx_prices: {종목코드: 종가} — pykrx에서 가져온 국내 종가
        """
        print("📈 ADR 괴리율 계산 중...")

        # 환율 먼저 조회
        fx_quote = self._fetch_quote("KRW=X", "USD/KRW", category="fx")
        if not fx_quote:
            print("  ⚠ 환율 조회 실패, ADR 괴리율 계산 불가")
            return []

        exchange_rate = fx_quote.close
        results = []

        for adr_ticker, mapping in ADR_MAPPING.items():
            adr_quote = self._fetch_quote(adr_ticker, f"{mapping['name']} ADR", category="adr")
            if not adr_quote:
                continue

            # 국내 종가 가져오기
            krx_code = mapping["krx_code"]
            krx_price = (krx_prices or {}).get(krx_code)

            if not krx_price:
                # KRX API로 직접 조회
                try:
                    from crawler.krx_api import fetch_stocks
                    today = date.today().strftime("%Y%m%d")
                    data = fetch_stocks([krx_code], today)
                    if krx_code in data:
                        krx_price = data[krx_code]["close"]
                except Exception:
                    pass

            if not krx_price:
                print(f"  ⚠ {mapping['name']} 국내 종가 없음, 괴리율 건너뜀")
                continue

            # 괴리율 계산
            adr_ratio = mapping.get("adr_ratio", 1)
            adr_converted = adr_quote.close * exchange_rate * adr_ratio
            spread_pct = (adr_converted - krx_price) / krx_price * 100

            direction = "premium" if spread_pct > 0.5 else "discount" if spread_pct < -0.5 else "neutral"

            results.append(ADRSpread(
                stock_name=mapping["name"],
                adr_ticker=adr_ticker,
                adr_price_usd=adr_quote.close,
                krw_price=krx_price,
                exchange_rate=exchange_rate,
                adr_converted_krw=round(adr_converted, 0),
                spread_pct=round(spread_pct, 2),
                direction=direction,
            ))

        return results

    # ──────────────────────────────────────────
    # 매크로 지표 (환율, 유가, 금리)
    # ──────────────────────────────────────────
    def fetch_macro(
        self,
        tickers: dict[str, str] | None = None,
    ) -> list[GlobalQuote]:
        """매크로 지표 조회"""
        target = tickers or MACRO_TICKERS
        print(f"💱 매크로 지표 {len(target)}건 조회 중...")

        results = []
        for ticker, name in target.items():
            category = "fx" if "=" in ticker else "commodity" if "F" in ticker else "rate"
            quote = self._fetch_quote(ticker, name, category=category)
            if quote:
                results.append(quote)

        return results

    # ──────────────────────────────────────────
    # 전체 스냅샷 (원스톱)
    # ──────────────────────────────────────────
    def fetch_full_snapshot(
        self,
        krx_prices: dict[str, int] | None = None,
        include_global: bool = True,
    ) -> GlobalSnapshot:
        """
        글로벌 벤치마크 전체 스냅샷 한번에 조회
        krx_prices: 국내 종가 (ADR 괴리율용)
        """
        print(f"\n{'='*40}")
        print("🌍 글로벌 벤치마크 스냅샷 수집")
        print(f"{'='*40}\n")

        sox = self.fetch_sox()
        adr_spreads = self.fetch_adr_spreads(krx_prices)

        global_stocks = []
        if include_global:
            global_stocks = self.fetch_global_semis()

        macro = self.fetch_macro()

        snapshot = GlobalSnapshot(
            sox=sox,
            adr_spreads=adr_spreads,
            global_stocks=global_stocks,
            macro=macro,
        )

        # 통계 출력
        total = (
            (1 if sox else 0)
            + len(adr_spreads)
            + len(global_stocks)
            + len(macro)
        )
        print(f"\n✓ 스냅샷 수집 완료: {total}건")
        if sox:
            print(f"  SOX: {sox.close:,.1f} ({sox.change_pct:+.1f}%)")
        if global_stocks:
            top = global_stocks[0]
            bottom = global_stocks[-1]
            print(f"  최고: {top.name} ({top.change_pct:+.1f}%)")
            print(f"  최저: {bottom.name} ({bottom.change_pct:+.1f}%)")

        return snapshot

    # ──────────────────────────────────────────
    # 히트맵 데이터 (향후 시각화용)
    # ──────────────────────────────────────────
    def get_heatmap_data(self, global_stocks: list[GlobalQuote]) -> list[dict]:
        """시각화용 히트맵 데이터"""
        return [
            {
                "name": s.name,
                "ticker": s.ticker,
                "change_pct": s.change_pct,
                "volume": s.volume,
                "ma20_gap": s.ma20_gap,
            }
            for s in global_stocks
        ]


# ──────────────────────────────────────────────
# 유틸: 빠른 조회 함수들
# ──────────────────────────────────────────────
def quick_sox() -> Optional[GlobalQuote]:
    """SOX 지수만 빠르게 조회"""
    return GlobalBenchmarkCrawler(lookback_days=25).fetch_sox()


def quick_snapshot() -> GlobalSnapshot:
    """전체 스냅샷 빠르게 조회"""
    return GlobalBenchmarkCrawler(lookback_days=25).fetch_full_snapshot()


# ──────────────────────────────────────────────
# CLI 테스트
# ──────────────────────────────────────────────
if __name__ == "__main__":
    print("=== 글로벌 벤치마크 크롤러 테스트 ===\n")

    if not HAS_YFINANCE:
        print("⚠ yfinance 미설치. pip install yfinance")
        print("목업 데이터로 포맷 테스트만 수행합니다.\n")

        # 목업 테스트
        mock_sox = GlobalQuote(
            ticker="^SOX", name="SOX (반도체지수)",
            close=5842.3, change=69.5, change_pct=1.2,
            ma5=5780.0, ma20=5650.0, ma5_gap=1.1, ma20_gap=3.4,
            category="index",
        )

        mock_adr = ADRSpread(
            stock_name="삼성전자", adr_ticker="SSNLF",
            adr_price_usd=42.50, krw_price=72800,
            exchange_rate=1385.2, adr_converted_krw=58873.0,
            spread_pct=0.3, direction="neutral",
        )

        mock_globals = [
            GlobalQuote(ticker="NVDA", name="NVIDIA", close=142.5, change=3.2, change_pct=2.3, category="stock"),
            GlobalQuote(ticker="TSM", name="TSMC", close=185.3, change=2.1, change_pct=1.1, category="stock"),
            GlobalQuote(ticker="ASML", name="ASML", close=912.4, change=-5.3, change_pct=-0.6, category="stock"),
            GlobalQuote(ticker="INTC", name="Intel", close=24.8, change=-0.8, change_pct=-3.1, category="stock"),
        ]

        mock_macro = [
            GlobalQuote(ticker="KRW=X", name="USD/KRW", close=1385.2, change=1.5, change_pct=0.1, category="fx"),
            GlobalQuote(ticker="CL=F", name="WTI 원유", close=69.5, change=-0.8, change_pct=-1.1, category="commodity"),
            GlobalQuote(ticker="^TNX", name="미국 10Y 금리", close=4.25, change=0.03, change_pct=0.03, category="rate"),
        ]

        snapshot = GlobalSnapshot(
            sox=mock_sox,
            adr_spreads=[mock_adr],
            global_stocks=mock_globals,
            macro=mock_macro,
        )

        print("[텔레그램 포맷]")
        print(snapshot.to_telegram())
        print("\n\n[Claude 프롬프트용]")
        print(snapshot.to_prompt_text())

    else:
        # 실제 조회
        crawler = GlobalBenchmarkCrawler(lookback_days=25)
        snapshot = crawler.fetch_full_snapshot()
        print("\n" + snapshot.to_telegram())
