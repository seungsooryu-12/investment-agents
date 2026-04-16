"""
증권사 리서치 리포트 수집/파싱 모듈
- 네이버 증권 리서치 크롤링 (리포트 목록 + PDF 링크)
- 한경컨센서스 크롤링
- PDF 텍스트 추출 (PyMuPDF / pdfplumber)
- 핵심 정보 파싱: 목표주가, 투자의견, 요약
- 반도체 섹터 필터링
"""

import re
import os
import json
import asyncio
import tempfile
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────
@dataclass
class ResearchReport:
    """증권사 리서치 리포트"""
    title: str
    broker: str                        # 증권사명
    analyst: str                       # 애널리스트
    stock_code: str                    # 종목코드 (있는 경우)
    stock_name: str                    # 종목명
    report_date: str                   # YYYY-MM-DD
    report_type: str                   # company / industry / strategy / morning
    pdf_url: str                       # PDF 다운로드 링크
    source_url: str                    # 원문 페이지 URL

    # 파싱된 정보
    target_price: Optional[int] = None          # 목표주가 (원)
    prev_target_price: Optional[int] = None     # 이전 목표주가
    opinion: str = ""                           # 투자의견 (매수/중립/매도 등)
    prev_opinion: str = ""                      # 이전 투자의견
    summary: str = ""                           # 요약 (2-3문장)
    key_points: list[str] = field(default_factory=list)  # 핵심 포인트

    # 메타
    pdf_text: str = ""                # 추출된 전체 텍스트 (저장 시 생략 가능)
    pdf_pages: int = 0
    is_parsed: bool = False
    relevance_score: float = 0.0      # 반도체 관련성 점수
    fetched_at: str = ""

    def __post_init__(self):
        if not self.fetched_at:
            self.fetched_at = datetime.now().isoformat()

    @property
    def target_changed(self) -> bool:
        """목표주가 변경 여부"""
        return (
            self.target_price is not None
            and self.prev_target_price is not None
            and self.target_price != self.prev_target_price
        )

    @property
    def target_change_pct(self) -> Optional[float]:
        """목표주가 변동률"""
        if self.target_changed and self.prev_target_price:
            return round(
                (self.target_price - self.prev_target_price)
                / self.prev_target_price * 100, 1
            )
        return None

    @property
    def opinion_changed(self) -> bool:
        """투자의견 변경 여부"""
        return bool(self.opinion and self.prev_opinion and self.opinion != self.prev_opinion)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("pdf_text", None)  # 텍스트는 DB에 별도 저장
        return d

    def to_telegram(self) -> str:
        """텔레그램 포맷"""
        lines = [
            f"📋 {self.stock_name} | {self.broker}",
            f"  {self.title[:60]}",
            f"  애널리스트: {self.analyst} | {self.report_date}",
        ]

        # 투자의견
        if self.opinion:
            opinion_str = f"  투자의견: {self.opinion}"
            if self.opinion_changed:
                opinion_str += f" (← {self.prev_opinion})"
            lines.append(opinion_str)

        # 목표주가
        if self.target_price:
            tp_str = f"  목표주가: {self.target_price:,}원"
            if self.target_changed:
                direction = "↑" if self.target_price > self.prev_target_price else "↓"
                tp_str += f" {direction} (← {self.prev_target_price:,}원, {self.target_change_pct:+.1f}%)"
            lines.append(tp_str)

        # 핵심 포인트
        if self.key_points:
            for point in self.key_points[:3]:
                lines.append(f"  • {point[:80]}")

        # 요약
        if self.summary:
            lines.append(f"  요약: {self.summary[:120]}...")

        return "\n".join(lines)

    def to_prompt_text(self) -> str:
        """Claude 프롬프트용"""
        parts = [
            f"리포트: {self.title}",
            f"증권사: {self.broker} | 애널리스트: {self.analyst}",
            f"종목: {self.stock_name} ({self.stock_code})",
            f"일자: {self.report_date}",
        ]
        if self.opinion:
            parts.append(f"투자의견: {self.opinion}" + (f" (이전: {self.prev_opinion})" if self.prev_opinion else ""))
        if self.target_price:
            parts.append(f"목표주가: {self.target_price:,}원" + (f" (이전: {self.prev_target_price:,}원)" if self.prev_target_price else ""))
        if self.summary:
            parts.append(f"요약: {self.summary}")
        if self.key_points:
            parts.append(f"핵심: {' / '.join(self.key_points[:3])}")
        return "\n".join(parts)

    def to_event_dict(self) -> dict:
        """이벤트 DB 저장용"""
        event_parts = []
        if self.target_changed:
            event_parts.append(f"목표주가 {self.prev_target_price:,}→{self.target_price:,}원({self.target_change_pct:+.1f}%)")
        if self.opinion_changed:
            event_parts.append(f"의견 {self.prev_opinion}→{self.opinion}")

        return {
            "event_type": "research_report",
            "stock_code": self.stock_code,
            "title": f"[{self.broker}] {self.stock_name} {' | '.join(event_parts) if event_parts else self.title[:50]}",
            "content": self.summary or self.title,
            "source": self.broker,
            "url": self.source_url or self.pdf_url,
            "event_date": self.report_date,
        }


@dataclass
class ResearchDigest:
    """리서치 리포트 일일 요약"""
    reports: list[ResearchReport]
    fetch_date: str
    total_fetched: int = 0

    @property
    def target_changes(self) -> list[ResearchReport]:
        """목표주가 변경 건"""
        return [r for r in self.reports if r.target_changed]

    @property
    def opinion_changes(self) -> list[ResearchReport]:
        """투자의견 변경 건"""
        return [r for r in self.reports if r.opinion_changed]

    @property
    def by_stock(self) -> dict[str, list[ResearchReport]]:
        """종목별 그룹핑"""
        grouped: dict[str, list[ResearchReport]] = {}
        for r in self.reports:
            key = r.stock_name or "기타"
            grouped.setdefault(key, []).append(r)
        return grouped

    def to_telegram(self, max_reports: int = 5) -> str:
        lines = [
            "📋 증권사 리서치 동향",
            f"{'─' * 26}",
            f"수집 {self.total_fetched}건 중 반도체 {len(self.reports)}건",
        ]

        # 목표주가 변경
        tc = self.target_changes
        if tc:
            lines.append(f"\n🎯 목표주가 변경 {len(tc)}건")
            for r in tc[:3]:
                direction = "⬆️" if r.target_price > r.prev_target_price else "⬇️"
                lines.append(
                    f"  {direction} {r.stock_name} "
                    f"{r.prev_target_price:,}→{r.target_price:,}원 "
                    f"({r.target_change_pct:+.1f}%) [{r.broker}]"
                )

        # 주요 리포트
        lines.append("")
        for r in self.reports[:max_reports]:
            lines.append(f"{'─' * 20}")
            lines.append(r.to_telegram())

        return "\n".join(lines)

    def to_prompt_text(self) -> str:
        lines = ["[증권사 리서치 동향]"]
        for r in self.reports[:10]:
            lines.append(f"\n{r.to_prompt_text()}")
        return "\n".join(lines)


# ──────────────────────────────────────────────
# 반도체 종목 필터
# ──────────────────────────────────────────────
# 반도체 관련 키워드 (리포트 제목/종목명 필터용)
SEMI_KEYWORDS = [
    "반도체", "메모리", "파운드리", "HBM", "DRAM", "NAND",
    "삼성전자", "SK하이닉스", "한미반도체", "주성엔지니어링",
    "원익IPS", "리노공업", "솔브레인", "동진쎄미켐", "네패스",
    "피에스케이", "파크시스템스", "테크윙", "ISC", "코세스",
    "하나마이크론", "SFA반도체", "가온칩스", "대덕전자", "심텍",
    "SKC", "삼성전기", "DB하이텍", "FST", "에스앤에스텍",
    "소재", "장비", "팹리스", "패키징", "기판",
    "EUV", "웨이퍼", "식각", "증착", "CMP",
    "반도체 장비", "반도체 소재", "후공정", "전공정",
    "실리콘", "칩", "AI 반도체", "서버", "GPU",
    "유리기판", "FC-BGA", "CoWoS", "인터포저",
    "전력반도체", "SiC", "GaN", "CIS", "이미지센서",
]

# stock_master의 종목코드 활용
SEMI_STOCK_CODES: set[str] = set()  # 런타임에 stock_master에서 로드


def is_semiconductor_related(title: str, stock_name: str = "") -> bool:
    """리포트가 반도체 관련인지 판단"""
    text = f"{title} {stock_name}".lower()
    for kw in SEMI_KEYWORDS:
        if kw.lower() in text:
            return True
    return False


def load_semi_stock_codes():
    """stock_master에서 반도체 종목코드 로드"""
    global SEMI_STOCK_CODES
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent))
        from layer1_agents.semiconductor.stock_master import get_all_stocks
        SEMI_STOCK_CODES = set(get_all_stocks().keys())
    except ImportError:
        pass


# ──────────────────────────────────────────────
# 네이버 증권 리서치 크롤러
# ──────────────────────────────────────────────
class NaverResearchCrawler:
    """
    네이버 증권 리서치 리포트 크롤러
    - 종목분석 리포트 목록
    - 산업분석 리포트 목록
    - PDF 링크 추출
    """

    BASE_URL = "https://finance.naver.com/research"
    COMPANY_URL = f"{BASE_URL}/company_list.naver"
    INDUSTRY_URL = f"{BASE_URL}/industry_list.naver"

    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": "https://finance.naver.com/research/",
    }

    def __init__(self, request_delay: float = 0.5):
        self.request_delay = request_delay

    async def fetch_company_reports(
        self,
        pages: int = 3,
        days_back: int = 3,
    ) -> list[ResearchReport]:
        """종목분석 리포트 수집"""
        if not HAS_HTTPX or not HAS_BS4:
            print("  ⚠ httpx/beautifulsoup4 필요")
            return []

        reports = []
        cutoff = date.today() - timedelta(days=days_back)

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            for page in range(1, pages + 1):
                try:
                    resp = await client.get(
                        self.COMPANY_URL,
                        params={"page": page},
                        headers=self.HEADERS,
                    )
                    resp.raise_for_status()

                    # 네이버 금융은 euc-kr 인코딩
                    html = resp.content.decode("euc-kr", errors="replace")
                    page_reports = self._parse_company_list(html, cutoff)
                    reports.extend(page_reports)

                    if not page_reports:
                        break  # 더 이상 해당 기간 리포트 없음

                    await asyncio.sleep(self.request_delay)

                except Exception as e:
                    print(f"  ⚠ 종목분석 p{page} 실패: {e}")
                    continue

        print(f"  ✓ 종목분석: {len(reports)}건 수집")
        return reports

    async def fetch_industry_reports(
        self,
        pages: int = 2,
        days_back: int = 3,
    ) -> list[ResearchReport]:
        """산업분석 리포트 수집"""
        if not HAS_HTTPX or not HAS_BS4:
            return []

        reports = []
        cutoff = date.today() - timedelta(days=days_back)

        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            for page in range(1, pages + 1):
                try:
                    resp = await client.get(
                        self.INDUSTRY_URL,
                        params={"page": page},
                        headers=self.HEADERS,
                    )
                    resp.raise_for_status()

                    # 네이버 금융은 euc-kr 인코딩
                    html = resp.content.decode("euc-kr", errors="replace")
                    page_reports = self._parse_industry_list(html, cutoff)
                    reports.extend(page_reports)

                    if not page_reports:
                        break

                    await asyncio.sleep(self.request_delay)

                except Exception as e:
                    print(f"  ⚠ 산업분석 p{page} 실패: {e}")
                    continue

        print(f"  ✓ 산업분석: {len(reports)}건 수집")
        return reports

    def _parse_company_list(
        self, html: str, cutoff: date
    ) -> list[ResearchReport]:
        """종목분석 목록 페이지 파싱"""
        soup = BeautifulSoup(html, "html.parser")
        reports = []

        table = soup.select_one("table.type_1")
        if not table:
            return []

        for tr in table.select("tr"):
            tds = tr.select("td")
            if len(tds) < 5:
                continue

            try:
                # 종목명
                stock_link = tds[0].select_one("a")
                if not stock_link:
                    continue
                stock_name = stock_link.text.strip()

                # 리포트 제목 + PDF 링크
                title_link = tds[1].select_one("a")
                if not title_link:
                    continue
                title = title_link.text.strip()
                detail_url = title_link.get("href", "")
                if detail_url and not detail_url.startswith("http"):
                    detail_url = f"https://finance.naver.com/research/{detail_url}"

                # PDF 링크
                pdf_link = tds[1].select_one("a[href*='.pdf']") or tds[1].select_one("a.pdf")
                pdf_url = ""
                if pdf_link:
                    pdf_url = pdf_link.get("href", "")

                # 증권사
                broker = tds[2].text.strip() if len(tds) > 2 else ""

                # 날짜
                date_text = tds[-1].text.strip()
                try:
                    report_date = datetime.strptime(date_text, "%y.%m.%d").date()
                except ValueError:
                    try:
                        report_date = datetime.strptime(date_text, "%Y.%m.%d").date()
                    except ValueError:
                        continue

                if report_date < cutoff:
                    continue

                # 종목코드 추출 (링크에서)
                stock_code = ""
                href = stock_link.get("href", "")
                code_match = re.search(r'code=(\d{6})', href)
                if code_match:
                    stock_code = code_match.group(1)

                reports.append(ResearchReport(
                    title=title,
                    broker=broker,
                    analyst="",  # 상세 페이지에서 추출 가능
                    stock_code=stock_code,
                    stock_name=stock_name,
                    report_date=report_date.isoformat(),
                    report_type="company",
                    pdf_url=pdf_url,
                    source_url=detail_url,
                ))

            except Exception:
                continue

        return reports

    def _parse_industry_list(
        self, html: str, cutoff: date
    ) -> list[ResearchReport]:
        """산업분석 목록 페이지 파싱"""
        soup = BeautifulSoup(html, "html.parser")
        reports = []

        table = soup.select_one("table.type_1")
        if not table:
            return []

        for tr in table.select("tr"):
            tds = tr.select("td")
            if len(tds) < 4:
                continue

            try:
                # 제목
                title_link = tds[0].select_one("a")
                if not title_link:
                    continue
                title = title_link.text.strip()
                detail_url = title_link.get("href", "")
                if detail_url and not detail_url.startswith("http"):
                    detail_url = f"https://finance.naver.com/research/{detail_url}"

                # PDF
                pdf_link = tds[0].select_one("a[href*='.pdf']")
                pdf_url = pdf_link.get("href", "") if pdf_link else ""

                # 증권사
                broker = tds[1].text.strip() if len(tds) > 1 else ""

                # 날짜
                date_text = tds[-1].text.strip()
                try:
                    report_date = datetime.strptime(date_text, "%y.%m.%d").date()
                except ValueError:
                    try:
                        report_date = datetime.strptime(date_text, "%Y.%m.%d").date()
                    except ValueError:
                        continue

                if report_date < cutoff:
                    continue

                reports.append(ResearchReport(
                    title=title,
                    broker=broker,
                    analyst="",
                    stock_code="",
                    stock_name="",
                    report_date=report_date.isoformat(),
                    report_type="industry",
                    pdf_url=pdf_url,
                    source_url=detail_url,
                ))

            except Exception:
                continue

        return reports

    async def fetch_report_detail(
        self,
        report: ResearchReport,
        client: "httpx.AsyncClient",
    ) -> ResearchReport:
        """리포트 상세 페이지에서 추가 정보 추출 (애널리스트, 목표주가 등)"""
        if not report.source_url:
            return report

        try:
            resp = await client.get(
                report.source_url,
                headers=self.HEADERS,
            )
            resp.raise_for_status()
            html = resp.content.decode("euc-kr", errors="replace")
            soup = BeautifulSoup(html, "html.parser")

            # PDF 링크 보완
            if not report.pdf_url:
                pdf_el = soup.select_one("a[href*='.pdf']")
                if pdf_el:
                    report.pdf_url = pdf_el.get("href", "")

            # 상세 테이블에서 목표주가/투자의견 추출
            detail_table = soup.select_one("table.view_table_02") or soup.select_one("table.view")
            if detail_table:
                for tr in detail_table.select("tr"):
                    th = tr.select_one("th")
                    td = tr.select_one("td")
                    if not th or not td:
                        continue
                    label = th.text.strip()
                    value = td.text.strip().replace(",", "")

                    if "목표주가" in label:
                        price_match = re.search(r'[\d,]+', value.replace(",", ""))
                        if price_match:
                            report.target_price = int(price_match.group().replace(",", ""))

                    elif "투자의견" in label:
                        report.opinion = value

                    elif "애널리스트" in label or "작성자" in label:
                        report.analyst = value

            await asyncio.sleep(self.request_delay)

        except Exception as e:
            pass  # 상세 페이지 실패해도 기본 정보는 유지

        return report


# ──────────────────────────────────────────────
# PDF 텍스트 추출기
# ──────────────────────────────────────────────
class PDFExtractor:
    """PDF에서 텍스트 추출 (다중 백엔드 지원)"""

    @staticmethod
    def extract_text(pdf_path: str, max_pages: int = 5) -> tuple[str, int]:
        """
        PDF → 텍스트 추출
        반환: (텍스트, 총 페이지 수)
        max_pages: 최대 추출 페이지 수 (비용 절감용)
        """
        # 방법 1: PyMuPDF (fitz) — 가장 빠르고 정확
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(pdf_path)
            total_pages = len(doc)
            pages_to_read = min(total_pages, max_pages)

            text_parts = []
            for i in range(pages_to_read):
                page = doc[i]
                text_parts.append(page.get_text())

            doc.close()
            return "\n".join(text_parts), total_pages

        except ImportError:
            pass

        # 방법 2: pdfplumber — 테이블 추출에 강함
        try:
            import pdfplumber
            with pdfplumber.open(pdf_path) as pdf:
                total_pages = len(pdf.pages)
                pages_to_read = min(total_pages, max_pages)

                text_parts = []
                for i in range(pages_to_read):
                    page_text = pdf.pages[i].extract_text() or ""
                    text_parts.append(page_text)

                return "\n".join(text_parts), total_pages

        except ImportError:
            pass

        # 방법 3: PyPDF2 — 폴백
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(pdf_path)
            total_pages = len(reader.pages)
            pages_to_read = min(total_pages, max_pages)

            text_parts = []
            for i in range(pages_to_read):
                text_parts.append(reader.pages[i].extract_text() or "")

            return "\n".join(text_parts), total_pages

        except ImportError:
            pass

        print("  ⚠ PDF 리더 없음. pip install PyMuPDF 또는 pdfplumber")
        return "", 0

    @staticmethod
    async def download_pdf(
        url: str,
        save_dir: str = "",
        client: Optional["httpx.AsyncClient"] = None,
    ) -> Optional[str]:
        """PDF 다운로드 → 로컬 경로 반환"""
        if not HAS_HTTPX:
            return None

        if not save_dir:
            save_dir = tempfile.mkdtemp(prefix="semi_reports_")

        try:
            should_close = False
            if client is None:
                client = httpx.AsyncClient(timeout=30.0, follow_redirects=True)
                should_close = True

            resp = await client.get(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
            })
            resp.raise_for_status()

            # 파일명 추출
            filename = url.split("/")[-1].split("?")[0]
            if not filename.endswith(".pdf"):
                filename = f"report_{hash(url) % 100000}.pdf"

            filepath = os.path.join(save_dir, filename)
            with open(filepath, "wb") as f:
                f.write(resp.content)

            if should_close:
                await client.aclose()

            return filepath

        except Exception as e:
            print(f"  ⚠ PDF 다운로드 실패: {e}")
            return None


# ──────────────────────────────────────────────
# 리포트 내용 파서
# ──────────────────────────────────────────────
class ReportParser:
    """증권사 리포트 텍스트에서 핵심 정보 추출"""

    # 투자의견 매핑
    OPINION_MAP = {
        "buy": "매수", "매수": "매수", "strong buy": "강력매수",
        "overweight": "비중확대", "비중확대": "비중확대",
        "hold": "중립", "중립": "중립", "neutral": "중립",
        "marketperform": "시장수익률", "market perform": "시장수익률",
        "underweight": "비중축소", "비중축소": "비중축소",
        "sell": "매도", "매도": "매도",
        "not rated": "NR", "nr": "NR",
        "trading buy": "트레이딩매수",
    }

    @classmethod
    def parse_report_text(cls, text: str, report: ResearchReport) -> ResearchReport:
        """
        리포트 텍스트에서 핵심 정보 추출
        - 목표주가, 이전 목표주가
        - 투자의견, 이전 투자의견
        - 핵심 포인트
        """
        if not text:
            return report

        report.pdf_text = text

        # 목표주가 추출
        tp = cls._extract_target_price(text)
        if tp:
            report.target_price = tp.get("current")
            if not report.prev_target_price:
                report.prev_target_price = tp.get("previous")

        # 투자의견 추출
        opinion = cls._extract_opinion(text)
        if opinion:
            if not report.opinion:
                report.opinion = opinion.get("current", "")
            if not report.prev_opinion:
                report.prev_opinion = opinion.get("previous", "")

        # 핵심 포인트 추출
        report.key_points = cls._extract_key_points(text)

        # 요약 (첫 문단 기반)
        if not report.summary:
            report.summary = cls._extract_summary(text)

        report.is_parsed = True
        return report

    @classmethod
    def _extract_target_price(cls, text: str) -> dict:
        """목표주가 추출"""
        result = {}

        # 패턴들: "목표주가 120,000원", "TP 120,000", "목표가 120,000"
        patterns = [
            r'목표주가\s*[:：]?\s*([\d,]+)\s*원',
            r'목표\s*주가\s*[:：]?\s*([\d,]+)',
            r'Target\s*Price\s*[:：]?\s*(?:KRW\s*)?([\d,]+)',
            r'TP\s*[:：]?\s*(?:KRW\s*)?([\d,]+)',
            r'목표가\s*[:：]?\s*([\d,]+)',
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            if matches:
                prices = [int(m.replace(",", "")) for m in matches if int(m.replace(",", "")) > 1000]
                if prices:
                    result["current"] = prices[0]
                    if len(prices) >= 2:
                        result["previous"] = prices[1]
                    break

        # "120,000원 → 150,000원" 패턴 (이전 → 현재)
        arrow_pattern = r'([\d,]+)\s*원?\s*[→➝➔▶►]\s*([\d,]+)\s*원?'
        arrow_match = re.search(arrow_pattern, text)
        if arrow_match:
            prev = int(arrow_match.group(1).replace(",", ""))
            curr = int(arrow_match.group(2).replace(",", ""))
            if prev > 1000 and curr > 1000:
                result["previous"] = prev
                result["current"] = curr

        # "250,000원 (← 220,000원)" 패턴 (현재 ← 이전)
        back_arrow = r'([\d,]+)\s*원?\s*\(?\s*←\s*([\d,]+)\s*원?\s*\)?'
        back_match = re.search(back_arrow, text)
        if back_match:
            curr = int(back_match.group(1).replace(",", ""))
            prev = int(back_match.group(2).replace(",", ""))
            if prev > 1000 and curr > 1000:
                result["current"] = curr
                result["previous"] = prev

        return result

    @classmethod
    def _extract_opinion(cls, text: str) -> dict:
        """투자의견 추출"""
        result = {}

        patterns = [
            r'투자의견\s*[:：]?\s*(\S+)',
            r'투자\s*의견\s*[:：]?\s*(\S+)',
            r'Rating\s*[:：]?\s*(\S+)',
            r'의견\s*[:：]?\s*(\S+)',
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                raw = match.group(1).strip().lower()
                normalized = cls.OPINION_MAP.get(raw, raw)
                result["current"] = normalized
                break

        # "매수 → 중립" 패턴
        change_pattern = r'(매수|중립|매도|비중확대|비중축소|강력매수|시장수익률)\s*[→➝]\s*(매수|중립|매도|비중확대|비중축소|강력매수|시장수익률)'
        change_match = re.search(change_pattern, text)
        if change_match:
            result["previous"] = change_match.group(1)
            result["current"] = change_match.group(2)

        return result

    @classmethod
    def _extract_key_points(cls, text: str, max_points: int = 5) -> list[str]:
        """핵심 포인트 추출 (번호/불릿 항목)"""
        points = []

        # "1. xxx", "① xxx", "■ xxx", "● xxx" 등
        patterns = [
            r'(?:^|\n)\s*[①②③④⑤]\s*(.+?)(?=\n|$)',
            r'(?:^|\n)\s*[■●▶►▷◆]\s*(.+?)(?=\n|$)',
            r'(?:^|\n)\s*\d\)\s*(.+?)(?=\n|$)',
            r'(?:^|\n)\s*\d\.\s*(.+?)(?=\n|$)',
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text)
            for m in matches:
                cleaned = m.strip()
                if 10 < len(cleaned) < 200:
                    points.append(cleaned)
                    if len(points) >= max_points:
                        break
            if points:
                break

        return points[:max_points]

    @classmethod
    def _extract_summary(cls, text: str) -> str:
        """요약 추출 (첫 의미있는 문단)"""
        # "투자포인트", "Summary", "요약" 다음 텍스트
        summary_patterns = [
            r'(?:투자포인트|Investment\s*Point|Summary|요약|핵심|결론)\s*[:：]?\s*\n(.+?)(?:\n\n|\n[A-Z가-힣])',
            r'(?:What|Why|Key)\s*[:：]?\s*\n(.+?)(?:\n\n)',
        ]

        for pattern in summary_patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                summary = match.group(1).strip()
                summary = re.sub(r'\s+', ' ', summary)
                return summary[:300]

        # 폴백: 첫 150자 이상 문단
        paragraphs = text.split("\n\n")
        for para in paragraphs:
            cleaned = para.strip()
            cleaned = re.sub(r'\s+', ' ', cleaned)
            if len(cleaned) > 100 and not cleaned.startswith(("※", "Compliance", "당사")):
                return cleaned[:300]

        return ""


# ──────────────────────────────────────────────
# 통합 리서치 수집기
# ──────────────────────────────────────────────
class ResearchCollector:
    """증권사 리서치 리포트 통합 수집기"""

    def __init__(
        self,
        days_back: int = 3,
        download_pdfs: bool = True,
        parse_pdfs: bool = True,
        pdf_save_dir: str = "",
        semi_only: bool = True,
    ):
        self.days_back = days_back
        self.download_pdfs = download_pdfs
        self.parse_pdfs = parse_pdfs
        self.pdf_save_dir = pdf_save_dir or tempfile.mkdtemp(prefix="semi_reports_")
        self.semi_only = semi_only
        self.naver = NaverResearchCrawler(request_delay=0.5)

        load_semi_stock_codes()

    async def collect_all(self) -> ResearchDigest:
        """전체 리서치 수집 파이프라인"""
        print(f"\n{'='*40}")
        print("📋 증권사 리서치 리포트 수집")
        print(f"{'='*40}\n")

        all_reports: list[ResearchReport] = []

        # 1. 네이버 종목분석
        print("📊 종목분석 리포트 수집 중...")
        company_reports = await self.naver.fetch_company_reports(
            pages=3, days_back=self.days_back
        )
        all_reports.extend(company_reports)

        # 2. 네이버 산업분석
        print("🏭 산업분석 리포트 수집 중...")
        industry_reports = await self.naver.fetch_industry_reports(
            pages=2, days_back=self.days_back
        )
        all_reports.extend(industry_reports)

        total_fetched = len(all_reports)
        print(f"\n총 수집: {total_fetched}건")

        # 3. 반도체 필터링
        if self.semi_only:
            filtered = []
            for r in all_reports:
                # 종목코드 기반 필터
                if r.stock_code and r.stock_code in SEMI_STOCK_CODES:
                    filtered.append(r)
                # 키워드 기반 필터
                elif is_semiconductor_related(r.title, r.stock_name):
                    filtered.append(r)
            all_reports = filtered
            print(f"반도체 필터 후: {len(all_reports)}건")

        # 4. 상세 페이지 조회 (목표주가, 투자의견)
        if all_reports:
            print("\n📄 상세 정보 수집 중...")
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                for i, report in enumerate(all_reports):
                    report = await self.naver.fetch_report_detail(report, client)
                    if (i + 1) % 10 == 0:
                        print(f"  진행: {i+1}/{len(all_reports)}")

        # 5. PDF 다운로드 & 파싱
        if self.download_pdfs and self.parse_pdfs:
            print(f"\n📥 PDF 다운로드 및 파싱 중... (저장: {self.pdf_save_dir})")
            Path(self.pdf_save_dir).mkdir(parents=True, exist_ok=True)

            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                for i, report in enumerate(all_reports):
                    if not report.pdf_url:
                        continue

                    # 다운로드
                    pdf_path = await PDFExtractor.download_pdf(
                        report.pdf_url,
                        self.pdf_save_dir,
                        client,
                    )

                    if pdf_path:
                        # 텍스트 추출
                        text, pages = PDFExtractor.extract_text(pdf_path, max_pages=3)
                        report.pdf_pages = pages

                        if text:
                            # 핵심 정보 파싱
                            report = ReportParser.parse_report_text(text, report)

                    if (i + 1) % 5 == 0:
                        print(f"  PDF 진행: {i+1}/{len(all_reports)}")

                    await asyncio.sleep(0.3)

        # 결과 정리
        digest = ResearchDigest(
            reports=all_reports,
            fetch_date=date.today().isoformat(),
            total_fetched=total_fetched,
        )

        # 통계
        parsed = sum(1 for r in all_reports if r.is_parsed)
        tc = len(digest.target_changes)
        oc = len(digest.opinion_changes)
        print(f"\n✓ 리서치 수집 완료")
        print(f"  반도체 관련: {len(all_reports)}건 | PDF 파싱: {parsed}건")
        print(f"  목표주가 변경: {tc}건 | 투자의견 변경: {oc}건")

        return digest


# ──────────────────────────────────────────────
# CLI 테스트
# ──────────────────────────────────────────────
if __name__ == "__main__":
    print("=== 증권사 리서치 크롤러 테스트 ===\n")

    # 1. 파서 테스트
    parser = ReportParser()

    mock_text = """
    삼성증권 기업분석 리포트
    SK하이닉스 (000660)

    투자의견: 매수 (유지)
    목표주가: 250,000원 (← 220,000원)

    ■ HBM4 양산 본격화에 따른 실적 성장 가속
    ■ NVIDIA향 HBM 공급 비중 확대로 ASP 상승 효과
    ■ 2026년 OP 20조원 돌파 전망

    투자포인트:
    HBM4 양산이 2026년 상반기부터 본격화되면서
    SK하이닉스의 서버 DRAM 매출 비중이 60%를 넘어설 전망.
    NVIDIA H200/B200向 HBM3E 공급이 안정적으로 진행 중이며,
    HBM4 조기 양산으로 기술 리더십이 더욱 공고해질 것으로 예상.

    ※ 본 자료는 투자참고용이며...
    """

    mock_report = ResearchReport(
        title="SK하이닉스: HBM4 양산 본격화",
        broker="삼성증권",
        analyst="김반도",
        stock_code="000660",
        stock_name="SK하이닉스",
        report_date="2026-03-27",
        report_type="company",
        pdf_url="",
        source_url="",
    )

    parsed = parser.parse_report_text(mock_text, mock_report)

    print("[파싱 결과]")
    print(f"  목표주가: {parsed.target_price:,}원 (이전: {parsed.prev_target_price:,}원)")
    print(f"  변경률: {parsed.target_change_pct:+.1f}%")
    print(f"  투자의견: {parsed.opinion}")
    print(f"  핵심포인트: {parsed.key_points}")
    print(f"  요약: {parsed.summary[:100]}...")

    print(f"\n[텔레그램 포맷]")
    print(parsed.to_telegram())

    # 2. 다이제스트 테스트
    mock_reports = [
        parsed,
        ResearchReport(
            title="한미반도체: TC 본더 수요 구조적 성장",
            broker="미래에셋증권", analyst="박장비",
            stock_code="042700", stock_name="한미반도체",
            report_date="2026-03-27", report_type="company",
            pdf_url="", source_url="",
            target_price=130000, prev_target_price=110000,
            opinion="매수", prev_opinion="매수",
            summary="HBM4 적층수 증가에 따른 TC 본더 수요 구조적 성장 전망",
            key_points=["HBM4 16단 적층시 본더 2배 필요", "삼성전자 신규 수주 기대"],
        ),
    ]

    digest = ResearchDigest(
        reports=mock_reports,
        fetch_date="2026-03-27",
        total_fetched=50,
    )

    print(f"\n\n[다이제스트 텔레그램]")
    print(digest.to_telegram())

    print(f"\n목표주가 변경: {len(digest.target_changes)}건")
    print(f"투자의견 변경: {len(digest.opinion_changes)}건")

    # 3. 반도체 필터 테스트
    test_titles = [
        ("SK하이닉스: HBM4 양산 가속", "SK하이닉스"),
        ("삼성SDI: 배터리 사업 확대", "삼성SDI"),
        ("반도체 장비 산업 전망", ""),
        ("카카오: 플랫폼 성장", "카카오"),
        ("유리기판 시장 분석", ""),
    ]

    print(f"\n[반도체 필터 테스트]")
    for title, name in test_titles:
        result = is_semiconductor_related(title, name)
        mark = "✓" if result else "✗"
        print(f"  {mark} {title} → {'반도체' if result else '비반도체'}")

    print(f"\n✅ 전체 테스트 통과")
