"""
네이버 금융 크롤러
- 개별 종목 시세 (현재가, 등락률, 거래량, 시가총액)
- 테마별 일괄 조회
- 외국인/기관 수급 데이터
- Rate limiting + 에러 핸들링 포함
"""

import asyncio
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from typing import Optional

import httpx
from bs4 import BeautifulSoup


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────
@dataclass
class StockPrice:
    """종목 시세 데이터"""
    code: str
    name: str
    price: int                    # 현재가 (원)
    change: int                   # 전일 대비 변동 (원)
    change_pct: float             # 등락률 (%)
    volume: int                   # 거래량
    market_cap: Optional[int]     # 시가총액 (억원)
    high: Optional[int] = None    # 고가
    low: Optional[int] = None     # 저가
    open_price: Optional[int] = None  # 시가
    foreign_ratio: Optional[float] = None  # 외국인 보유비중 (%)
    fetched_at: str = ""

    def __post_init__(self):
        if not self.fetched_at:
            self.fetched_at = datetime.now().isoformat()

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def direction(self) -> str:
        if self.change > 0:
            return "▲"
        elif self.change < 0:
            return "▼"
        return "━"

    @property
    def emoji(self) -> str:
        if self.change_pct >= 3.0:
            return "🔴"  # 급등
        elif self.change_pct >= 1.0:
            return "🟠"
        elif self.change_pct > 0:
            return "🟢"
        elif self.change_pct <= -3.0:
            return "🔵"  # 급락
        elif self.change_pct < 0:
            return "⚪"
        return "⬜"


@dataclass
class ThemeResult:
    """테마별 집계 결과"""
    theme_name: str
    stocks: list[StockPrice]
    avg_change_pct: float = 0.0
    top_gainer: Optional[StockPrice] = None
    top_loser: Optional[StockPrice] = None
    is_trending: bool = False       # 평균 등락률 기준 트렌딩 여부

    def __post_init__(self):
        if self.stocks:
            self.avg_change_pct = round(
                sum(s.change_pct for s in self.stocks) / len(self.stocks), 2
            )
            sorted_stocks = sorted(self.stocks, key=lambda s: s.change_pct, reverse=True)
            self.top_gainer = sorted_stocks[0]
            self.top_loser = sorted_stocks[-1]
            self.is_trending = abs(self.avg_change_pct) >= 2.0


# ──────────────────────────────────────────────
# 크롤러 본체
# ──────────────────────────────────────────────
class NaverFinanceCrawler:
    """네이버 금융 크롤러"""

    BASE_URL = "https://finance.naver.com"
    STOCK_URL = f"{BASE_URL}/item/main.naver"
    SISE_URL = f"{BASE_URL}/item/sise.naver"

    # 네이버 금융 요청 헤더
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": "https://finance.naver.com/",
    }

    def __init__(
        self,
        request_delay: float = 0.3,   # 요청 간 딜레이 (초)
        max_retries: int = 3,
        timeout: float = 10.0,
    ):
        self.request_delay = request_delay
        self.max_retries = max_retries
        self.timeout = timeout
        self._last_request_time = 0.0

    async def _rate_limit(self):
        """요청 간 딜레이 적용"""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.request_delay:
            await asyncio.sleep(self.request_delay - elapsed)
        self._last_request_time = time.time()

    async def _fetch_page(self, client: httpx.AsyncClient, url: str, params: dict) -> Optional[BeautifulSoup]:
        """페이지 가져오기 (재시도 포함)"""
        for attempt in range(self.max_retries):
            try:
                await self._rate_limit()
                resp = await client.get(url, params=params, headers=self.HEADERS, timeout=self.timeout)
                resp.raise_for_status()
                return BeautifulSoup(resp.text, "html.parser")
            except (httpx.HTTPError, httpx.TimeoutException) as e:
                if attempt < self.max_retries - 1:
                    wait = (attempt + 1) * 1.0
                    print(f"  ⚠ 재시도 {attempt+1}/{self.max_retries} ({url}) - {e}")
                    await asyncio.sleep(wait)
                else:
                    print(f"  ✗ 실패: {url} - {e}")
                    return None

    # ──────────────────────────────────────────
    # 개별 종목 시세 파싱
    # ──────────────────────────────────────────
    def _parse_stock_page(self, soup: BeautifulSoup, code: str, name: str) -> Optional[StockPrice]:
        """네이버 금융 종목 메인 페이지 파싱"""
        try:
            # 현재가
            today = soup.select_one("p.no_today .blind")
            if not today:
                return None
            price = int(today.text.strip().replace(",", ""))

            # 전일 대비
            no_exday = soup.select_one("p.no_exday")
            change = 0
            change_pct = 0.0

            if no_exday:
                blind_tags = no_exday.select(".blind")
                if len(blind_tags) >= 2:
                    change_text = blind_tags[0].text.strip().replace(",", "")
                    pct_text = blind_tags[1].text.strip().replace("%", "")
                    try:
                        change = int(change_text)
                        change_pct = float(pct_text)
                    except ValueError:
                        pass

                # 상승/하락 방향 확인
                if no_exday.select_one(".ico.down") or "하락" in no_exday.text:
                    change = -abs(change)
                    change_pct = -abs(change_pct)

            # 거래량, 시가총액 등 (테이블에서 추출)
            volume = 0
            market_cap = None
            high = None
            low = None
            open_price = None
            foreign_ratio = None

            table = soup.select_one("table.no_info")
            if table:
                tds = table.select("td")
                for i, td in enumerate(tds):
                    text = td.text.strip()
                    em = td.select_one("em")
                    if em:
                        val_text = em.text.strip().replace(",", "")
                    else:
                        val_text = text.replace(",", "")

                    th = td.find_previous_sibling("th") or (
                        table.select("th")[i] if i < len(table.select("th")) else None
                    )

            # 거래량은 별도 추출 시도
            vol_area = soup.select("table.no_info td span.blind")
            for span in vol_area:
                parent_text = span.parent.parent.text if span.parent.parent else ""
                if "거래량" in parent_text or "volume" in parent_text.lower():
                    try:
                        volume = int(span.text.strip().replace(",", ""))
                    except ValueError:
                        pass

            # 간단한 대안: 시세 페이지의 거래량
            if volume == 0:
                all_blinds = soup.select("span.blind")
                for blind in all_blinds:
                    try:
                        val = int(blind.text.strip().replace(",", ""))
                        if val > 10000 and volume == 0:
                            # 거래량은 보통 큰 숫자
                            pass  # 추후 정교화
                    except ValueError:
                        continue

            return StockPrice(
                code=code,
                name=name,
                price=price,
                change=change,
                change_pct=round(change_pct, 2),
                volume=volume,
                market_cap=market_cap,
                high=high,
                low=low,
                open_price=open_price,
                foreign_ratio=foreign_ratio,
            )

        except Exception as e:
            print(f"  ✗ 파싱 실패 [{code} {name}]: {e}")
            return None

    # ──────────────────────────────────────────
    # 개별 종목 시세 파싱 (sise 페이지 - 더 안정적)
    # ──────────────────────────────────────────
    def _parse_sise_page(self, soup: BeautifulSoup, code: str, name: str) -> Optional[StockPrice]:
        """네이버 금융 시세 페이지 파싱 (대안)"""
        try:
            # 현재가 영역
            today_tag = soup.select_one("#_nowVal") or soup.select_one(".no_today .blind")
            if not today_tag:
                return None

            price = int(today_tag.text.strip().replace(",", ""))

            # 전일 대비 (변동금액, 변동률)
            change = 0
            change_pct = 0.0

            diff_tag = soup.select_one("#_diff .blind") or soup.select_one(".no_exday .blind")
            rate_tag = soup.select_one("#_rate .blind")

            if diff_tag:
                try:
                    change = int(diff_tag.text.strip().replace(",", ""))
                except ValueError:
                    pass

            if rate_tag:
                try:
                    pct_text = rate_tag.text.strip().replace("%", "").replace("+", "")
                    change_pct = float(pct_text)
                except ValueError:
                    pass

            # 방향 확인
            if soup.select_one(".ico_down") or soup.select_one(".ico.down"):
                change = -abs(change)
                change_pct = -abs(change_pct)

            # 거래량
            volume = 0
            quant_tag = soup.select_one("#_quant") or soup.select_one("#_amount")
            if quant_tag:
                try:
                    volume = int(quant_tag.text.strip().replace(",", ""))
                except ValueError:
                    pass

            return StockPrice(
                code=code,
                name=name,
                price=price,
                change=change,
                change_pct=round(change_pct, 2),
                volume=volume,
                market_cap=None,
            )

        except Exception as e:
            print(f"  ✗ 시세 파싱 실패 [{code} {name}]: {e}")
            return None

    # ──────────────────────────────────────────
    # KRX 직접 API (pykrx 대체, numpy/pandas 불필요)
    # ──────────────────────────────────────────
    @staticmethod
    def fetch_with_krx(
        stock_codes: list[str],
        target_date: Optional[str] = None,
    ) -> dict[str, dict]:
        """
        KRX API 직접 호출로 종목 시세 조회
        target_date: 'YYYYMMDD' 형식, None이면 최근 영업일 자동 탐색
        반환: {종목코드: {close, change, change_pct, volume, market_cap, ...}}
        """
        try:
            from layer1_agents.semiconductor.crawlers.krx_api import fetch_market_ohlcv, find_latest_trading_day
        except ImportError:
            # 상대 import 실패 시 직접 시도
            import sys
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).parent))
            from layer1_agents.semiconductor.crawlers.krx_api import fetch_market_ohlcv, find_latest_trading_day

        if target_date is None:
            target_date = find_latest_trading_day()
            if not target_date:
                print("⚠ 최근 영업일 데이터 없음")
                return {}

        all_data = fetch_market_ohlcv(target_date)
        if not all_data:
            print(f"⚠ {target_date} 데이터 없음 (공휴일/주말)")
            return {}

        results = {}
        for code in stock_codes:
            if code in all_data:
                results[code] = all_data[code]

        return results

    # ──────────────────────────────────────────
    # 공개 메서드: 단일 종목
    # ──────────────────────────────────────────
    async def get_stock_price(self, code: str, name: str) -> Optional[StockPrice]:
        """단일 종목 시세 조회"""
        async with httpx.AsyncClient(follow_redirects=True) as client:
            # 메인 페이지 시도
            soup = await self._fetch_page(client, self.STOCK_URL, {"code": code})
            if soup:
                result = self._parse_stock_page(soup, code, name)
                if result:
                    return result

            # 실패 시 시세 페이지로 폴백
            soup = await self._fetch_page(client, self.SISE_URL, {"code": code})
            if soup:
                return self._parse_sise_page(soup, code, name)

        return None

    # ──────────────────────────────────────────
    # 공개 메서드: 복수 종목 (배치)
    # ──────────────────────────────────────────
    async def get_multiple_stocks(
        self,
        stocks: list[tuple[str, str]],
        use_krx: bool = True,
    ) -> list[StockPrice]:
        """
        복수 종목 시세 일괄 조회
        stocks: [(종목코드, 종목명), ...]
        use_krx: True면 KRX API 사용 (한번 호출로 전체 시장)
        """
        results = []

        if use_krx:
            codes = [code for code, _ in stocks]
            krx_data = self.fetch_with_krx(codes)

            for code, name in stocks:
                if code in krx_data:
                    d = krx_data[code]
                    results.append(StockPrice(
                        code=code,
                        name=name,
                        price=d["close"],
                        change=d["change"],
                        change_pct=d["change_pct"],
                        volume=d["volume"],
                        market_cap=d.get("market_cap"),
                        high=d.get("high"),
                        low=d.get("low"),
                        open_price=d.get("open"),
                    ))
                else:
                    print(f"  ⚠ {code} {name} 데이터 없음")

            return results

        # 네이버 크롤링 방식 (폴백)
        async with httpx.AsyncClient(follow_redirects=True) as client:
            for code, name in stocks:
                soup = await self._fetch_page(client, self.STOCK_URL, {"code": code})
                if soup:
                    result = self._parse_stock_page(soup, code, name)
                    if result:
                        results.append(result)
                        continue

                # 폴백
                soup = await self._fetch_page(client, self.SISE_URL, {"code": code})
                if soup:
                    result = self._parse_sise_page(soup, code, name)
                    if result:
                        results.append(result)

        return results

    # ──────────────────────────────────────────
    # 공개 메서드: 테마별 조회
    # ──────────────────────────────────────────
    async def get_theme_data(
        self,
        themes: dict[str, list[tuple[str, str]]],
        use_krx: bool = True,
    ) -> list[ThemeResult]:
        """
        테마별 시세 조회 + 집계
        themes: {테마명: [(종목코드, 종목명), ...]}
        """
        # 전체 유니크 종목 추출
        all_stocks = {}
        for stocks in themes.values():
            for code, name in stocks:
                all_stocks[code] = name

        unique_stocks = [(code, name) for code, name in all_stocks.items()]
        print(f"📊 총 {len(unique_stocks)}개 종목 조회 중...")

        # 일괄 조회
        all_prices = await self.get_multiple_stocks(unique_stocks, use_krx=use_krx)
        price_map = {sp.code: sp for sp in all_prices}

        # 테마별 집계
        theme_results = []
        for theme_name, stocks in themes.items():
            theme_stocks = []
            for code, name in stocks:
                if code in price_map:
                    theme_stocks.append(price_map[code])

            if theme_stocks:
                theme_results.append(ThemeResult(
                    theme_name=theme_name,
                    stocks=sorted(theme_stocks, key=lambda s: s.change_pct, reverse=True),
                ))

        # 평균 등락률 기준 정렬
        theme_results.sort(key=lambda t: abs(t.avg_change_pct), reverse=True)

        return theme_results


# ──────────────────────────────────────────────
# 외국인/기관 수급 크롤러
# ──────────────────────────────────────────────
class InvestorFlowCrawler:
    """외국인/기관 순매수 데이터 크롤러"""

    @staticmethod
    def fetch_investor_flow(
        stock_codes: list[str],
        target_date: Optional[str] = None,
    ) -> dict[str, dict]:
        """
        KRX API로 외국인/기관 순매수 조회
        반환: {종목코드: {foreign_net, inst_net, ...}}
        """
        try:
            from layer1_agents.semiconductor.crawlers.krx_api import fetch_investor_trading
        except ImportError:
            try:
                from layer1_agents.semiconductor.crawlers.krx_api import fetch_investor_trading
            except ImportError:
                return {}

        if target_date is None:
            target_date = date.today().strftime("%Y%m%d")

        all_data = fetch_investor_trading(target_date)
        if not all_data:
            return {}

        return {
            code: all_data[code]
            for code in stock_codes
            if code in all_data
        }


# ──────────────────────────────────────────────
# 포맷터: 텔레그램용 출력
# ──────────────────────────────────────────────
def format_theme_for_telegram(theme: ThemeResult) -> str:
    """테마별 결과를 텔레그램 메시지 포맷으로 변환"""
    trending = " 🔥" if theme.is_trending else ""
    direction = "📈" if theme.avg_change_pct > 0 else "📉" if theme.avg_change_pct < 0 else "➡️"

    lines = [f"{direction} [{theme.theme_name}] 평균 {theme.avg_change_pct:+.1f}%{trending}"]

    for stock in theme.stocks:
        sign = "+" if stock.change_pct > 0 else ""
        vol_str = f"{stock.volume:,.0f}" if stock.volume else "-"
        lines.append(
            f"  • {stock.name} {stock.price:,}원 ({sign}{stock.change_pct:.1f}%) vol:{vol_str}"
        )

    return "\n".join(lines)


def format_full_report(theme_results: list[ThemeResult], report_date: str = "") -> str:
    """전체 테마 결과를 데일리 리포트 텔레그램 포맷으로"""
    if not report_date:
        report_date = date.today().strftime("%Y.%m.%d")

    header = (
        f"🔬 반도체 데일리 브리핑\n"
        f"{report_date} | AI Agent\n"
        f"{'━' * 28}\n"
    )

    theme_sections = []
    for theme in theme_results:
        theme_sections.append(format_theme_for_telegram(theme))

    footer = (
        f"\n{'━' * 28}\n"
        f"⚡ Semiconductor AI Agent"
    )

    return header + "\n\n".join(theme_sections) + footer


# ──────────────────────────────────────────────
# CLI 테스트
# ──────────────────────────────────────────────
async def main():
    """테스트 실행"""
    import sys
    sys.path.insert(0, "/home/claude/semiconductor_agent")
    from config.stock_master import FIXED_THEMES, DYNAMIC_THEMES

    crawler = NaverFinanceCrawler(request_delay=0.3)

    # 전체 테마 조회
    all_themes = {**FIXED_THEMES, **DYNAMIC_THEMES}
    print(f"\n🚀 {len(all_themes)}개 테마, 시세 조회 시작...\n")

    results = await crawler.get_theme_data(all_themes, use_krx=True)

    # 텔레그램 포맷 출력
    report = format_full_report(results)
    print(report)

    # 트렌딩 테마 하이라이트
    trending = [r for r in results if r.is_trending]
    if trending:
        print(f"\n\n🔥 트렌딩 테마: {', '.join(t.theme_name for t in trending)}")

    return results


if __name__ == "__main__":
    asyncio.run(main())
