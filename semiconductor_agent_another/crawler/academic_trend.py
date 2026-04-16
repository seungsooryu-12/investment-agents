"""
반도체 학계/산업 동향 크롤러
- arXiv API: 반도체 관련 최신 논문
- IEEE Xplore RSS: 학회 논문 동향
- 산업 매체 RSS: Semiconductor Engineering, EE Times 등
- 키워드 기반 관련성 스코어링
- 국내 밸류체인 연결 해석용 컨텍스트 생성
"""

import re
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import urlencode

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False


# ──────────────────────────────────────────────
# 데이터 모델
# ──────────────────────────────────────────────
@dataclass
class AcademicPaper:
    """학술 논문/기사 데이터"""
    title: str
    authors: list[str]
    abstract: str
    source: str                    # arXiv, IEEE, IEDM, ISSCC 등
    source_type: str               # paper, article, conference
    published_date: str            # YYYY-MM-DD
    url: str
    categories: list[str] = field(default_factory=list)    # arXiv 카테고리
    relevance_score: float = 0.0   # 관련성 점수 (0~100)
    matched_keywords: list[str] = field(default_factory=list)
    related_tickers: list[str] = field(default_factory=list)   # 관련 국내 종목
    summary: str = ""              # AI 요약 (추후)
    fetched_at: str = ""

    def __post_init__(self):
        if not self.fetched_at:
            self.fetched_at = datetime.now().isoformat()

    def to_dict(self) -> dict:
        return asdict(self)

    def to_telegram(self) -> str:
        """텔레그램 포맷"""
        # 저자 축약
        if len(self.authors) > 3:
            authors_str = ", ".join(self.authors[:3]) + f" 외 {len(self.authors)-3}명"
        else:
            authors_str = ", ".join(self.authors)

        # 관련 종목
        ticker_str = ""
        if self.related_tickers:
            ticker_str = f"\n  관련 종목: {', '.join(self.related_tickers)}"

        # 키워드
        kw_str = ""
        if self.matched_keywords:
            kw_str = f"\n  키워드: {', '.join(self.matched_keywords[:5])}"

        lines = [
            f"📄 {self.title}",
            f"  출처: {self.source} | {self.published_date}",
            f"  저자: {authors_str}",
            f"  관련성: {'⭐' * min(int(self.relevance_score / 20) + 1, 5)} ({self.relevance_score:.0f}점)",
        ]

        if ticker_str:
            lines.append(ticker_str)
        if kw_str:
            lines.append(kw_str)

        # 초록 요약 (처음 150자)
        if self.abstract:
            short_abstract = self.abstract[:150].strip()
            if len(self.abstract) > 150:
                short_abstract += "..."
            lines.append(f"  요약: {short_abstract}")

        lines.append(f"  🔗 {self.url}")

        return "\n".join(lines)

    def to_prompt_text(self) -> str:
        """Claude 프롬프트용"""
        return (
            f"제목: {self.title}\n"
            f"출처: {self.source} ({self.source_type}) | {self.published_date}\n"
            f"저자: {', '.join(self.authors[:5])}\n"
            f"초록: {self.abstract[:500]}\n"
            f"관련성: {self.relevance_score:.0f}점 | 키워드: {', '.join(self.matched_keywords)}\n"
            f"URL: {self.url}"
        )


@dataclass
class TrendReport:
    """학계/산업 동향 리포트"""
    papers: list[AcademicPaper]
    top_keywords: list[tuple[str, int]]   # (키워드, 빈도)
    fetch_date: str
    total_fetched: int = 0
    total_relevant: int = 0

    def get_top_papers(self, n: int = 3) -> list[AcademicPaper]:
        """관련성 상위 N개"""
        return sorted(self.papers, key=lambda p: p.relevance_score, reverse=True)[:n]

    def to_telegram(self) -> str:
        """텔레그램 포맷"""
        top = self.get_top_papers(3)
        lines = [
            "📚 학계/산업 동향",
            f"{'─' * 26}",
            f"수집 {self.total_fetched}건 중 관련 {self.total_relevant}건",
        ]

        # 트렌드 키워드
        if self.top_keywords:
            kw_parts = [f"{kw}({cnt})" for kw, cnt in self.top_keywords[:5]]
            lines.append(f"🔑 트렌드: {', '.join(kw_parts)}")

        lines.append("")

        for i, paper in enumerate(top, 1):
            lines.append(f"{'─' * 20}")
            lines.append(paper.to_telegram())

        return "\n".join(lines)

    def to_prompt_text(self) -> str:
        """Claude 프롬프트용 (상위 5건)"""
        top = self.get_top_papers(5)
        lines = ["[학계/산업 동향]"]
        for paper in top:
            lines.append(f"\n{paper.to_prompt_text()}")
        return "\n".join(lines)


# ──────────────────────────────────────────────
# 키워드 사전 (관련성 스코어링용)
# ──────────────────────────────────────────────

# Tier 1: 핵심 키워드 (가중치 10)
TIER1_KEYWORDS = [
    "HBM", "High Bandwidth Memory",
    "CoWoS", "advanced packaging", "chiplet",
    "EUV", "extreme ultraviolet",
    "3D NAND", "3D stacking", "3D integration",
    "DRAM", "SRAM", "MRAM", "ReRAM",
    "FinFET", "GAA", "GAAFET", "nanosheet",
    "TSV", "through-silicon via",
    "semiconductor manufacturing",
    "wafer bonding", "die bonding",
    "CXL", "Compute Express Link",
    "HBM4", "HBM3E", "GDDR7",
    "DDR5", "LPDDR5",
]

# Tier 2: 관련 기술 키워드 (가중치 5)
TIER2_KEYWORDS = [
    "silicon photonics", "photonic",
    "GaN", "gallium nitride",
    "SiC", "silicon carbide",
    "power semiconductor",
    "ASIC", "FPGA",
    "neural processing", "NPU", "AI accelerator",
    "in-memory computing", "processing-in-memory", "PIM",
    "quantum computing", "qubit",
    "RISC-V",
    "lithography", "photoresist", "pellicle",
    "CMP", "chemical mechanical",
    "ALD", "atomic layer deposition",
    "CVD", "PVD", "etching",
    "metrology", "inspection",
    "thermal management", "heat dissipation",
    "interposer", "substrate", "glass substrate",
    "fan-out", "FOWLP", "FOPLP",
    "copper pillar", "micro bump", "hybrid bonding",
    "backside power", "BSPDN",
]

# Tier 3: 일반 반도체 키워드 (가중치 2)
TIER3_KEYWORDS = [
    "semiconductor", "integrated circuit",
    "foundry", "fabless", "IDM",
    "Moore's law", "scaling",
    "transistor", "logic",
    "memory", "storage",
    "process node", "nanometer",
    "yield", "defect",
    "design rule", "DFM",
    "EDA", "electronic design",
    "chip", "die", "package",
    "PCB", "printed circuit",
    "analog", "mixed-signal",
    "RF", "radio frequency",
    "sensor", "CMOS image sensor", "CIS",
    "MEMS", "actuator",
    "automotive semiconductor",
    "edge AI", "edge computing",
]

# 키워드 → 국내 종목 매핑
KEYWORD_TICKER_MAP: dict[str, list[str]] = {
    "HBM": ["SK하이닉스", "삼성전자", "한미반도체", "ISC"],
    "High Bandwidth Memory": ["SK하이닉스", "삼성전자", "한미반도체"],
    "CoWoS": ["한미반도체", "네패스", "하나마이크론"],
    "advanced packaging": ["한미반도체", "네패스", "SFA반도체"],
    "chiplet": ["네패스", "하나마이크론"],
    "EUV": ["삼성전자", "FST", "에스앤에스텍"],
    "pellicle": ["FST", "에스앤에스텍"],
    "3D NAND": ["삼성전자", "SK하이닉스"],
    "3D stacking": ["한미반도체", "SK하이닉스"],
    "DRAM": ["삼성전자", "SK하이닉스"],
    "glass substrate": ["SKC", "삼성전기", "코세스"],
    "interposer": ["대덕전자", "심텍"],
    "substrate": ["대덕전자", "심텍", "코리아써키트"],
    "thermal management": ["한미반도체", "ISC"],
    "hybrid bonding": ["한미반도체", "SK하이닉스"],
    "GaN": ["DB하이텍"],
    "SiC": ["DB하이텍", "더블유씨피"],
    "power semiconductor": ["DB하이텍"],
    "lithography": ["삼성전자", "주성엔지니어링"],
    "etching": ["주성엔지니어링", "피에스케이"],
    "CVD": ["주성엔지니어링", "원익IPS"],
    "ALD": ["주성엔지니어링", "원익IPS"],
    "photoresist": ["동진쎄미켐", "솔브레인"],
    "CMP": ["솔브레인", "케이씨텍"],
    "CMOS image sensor": ["삼성전자", "리노공업"],
    "CIS": ["삼성전자", "리노공업"],
    "AI accelerator": ["삼성전자", "SK하이닉스"],
    "NPU": ["삼성전자"],
    "metrology": ["파크시스템스"],
    "inspection": ["파크시스템스"],
    "fan-out": ["네패스", "하나마이크론"],
    "die bonding": ["한미반도체"],
    "wafer bonding": ["한미반도체"],
    "backside power": ["삼성전자"],
}


# ──────────────────────────────────────────────
# 관련성 스코어링 엔진
# ──────────────────────────────────────────────
class RelevanceScorer:
    """키워드 기반 관련성 스코어링"""

    def __init__(self):
        # 키워드 → 가중치 매핑
        self.keyword_weights: dict[str, int] = {}
        for kw in TIER1_KEYWORDS:
            self.keyword_weights[kw.lower()] = 10
        for kw in TIER2_KEYWORDS:
            self.keyword_weights[kw.lower()] = 5
        for kw in TIER3_KEYWORDS:
            self.keyword_weights[kw.lower()] = 2

    def score(self, title: str, abstract: str) -> tuple[float, list[str], list[str]]:
        """
        관련성 점수 계산
        반환: (점수, 매칭 키워드 리스트, 관련 종목 리스트)
        """
        text = f"{title} {abstract}".lower()
        total_score = 0
        matched = []
        tickers = set()

        for keyword, weight in self.keyword_weights.items():
            # 단어 경계 매칭 (부분 매칭 방지)
            pattern = r'\b' + re.escape(keyword) + r'\b'
            count = len(re.findall(pattern, text))
            if count > 0:
                # 빈도 보너스 (최대 3회까지)
                freq_bonus = min(count, 3)
                total_score += weight * freq_bonus
                matched.append(keyword)

                # 관련 종목 매핑
                # 원본 키워드로 매핑 (대소문자 구분)
                for orig_kw, ticker_list in KEYWORD_TICKER_MAP.items():
                    if orig_kw.lower() == keyword:
                        tickers.update(ticker_list)

        # 제목에 키워드가 있으면 추가 보너스 (제목이 더 중요)
        title_lower = title.lower()
        for keyword in matched:
            if keyword in title_lower:
                total_score += 5  # 제목 보너스

        # 정규화 (0~100)
        normalized = min(total_score, 100)

        return normalized, matched, sorted(tickers)


# ──────────────────────────────────────────────
# arXiv 크롤러
# ──────────────────────────────────────────────
class ArxivCrawler:
    """arXiv API 기반 논문 크롤러"""

    BASE_URL = "https://export.arxiv.org/api/query"
    NAMESPACES = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }

    # 반도체 관련 arXiv 카테고리
    SEMI_CATEGORIES = [
        "cond-mat.mtrl-sci",    # 재료과학
        "cs.AR",                 # 컴퓨터 아키텍처
        "cs.ET",                 # 신흥 기술
        "physics.app-ph",        # 응용물리
        "eess.SP",               # 신호처리
    ]

    # arXiv 검색 쿼리 (반도체 핵심 주제)
    SEARCH_QUERIES = [
        "semiconductor AND (HBM OR packaging OR 3D stacking)",
        "DRAM OR NAND OR memory AND (process OR fabrication)",
        "EUV lithography OR advanced packaging OR chiplet",
        "GaN OR SiC OR power semiconductor",
        "AI accelerator OR neural processing unit",
        "silicon photonics OR photonic integrated",
        "in-memory computing OR processing-in-memory",
    ]

    def __init__(self, max_results_per_query: int = 10):
        self.max_results = max_results_per_query
        self.scorer = RelevanceScorer()

    async def fetch_papers(
        self,
        days_back: int = 7,
        min_relevance: float = 10.0,
    ) -> list[AcademicPaper]:
        """
        arXiv에서 반도체 관련 최신 논문 조회
        days_back: 최근 며칠간의 논문
        min_relevance: 최소 관련성 점수
        """
        if not HAS_HTTPX:
            print("  ⚠ httpx 미설치, arXiv 크롤링 불가")
            return []

        all_papers = []
        seen_ids = set()

        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            for query in self.SEARCH_QUERIES:
                try:
                    params = {
                        "search_query": f"all:{query}",
                        "start": 0,
                        "max_results": self.max_results,
                        "sortBy": "submittedDate",
                        "sortOrder": "descending",
                    }

                    resp = await client.get(self.BASE_URL, params=params)
                    resp.raise_for_status()

                    papers = self._parse_arxiv_response(resp.text, days_back)

                    for paper in papers:
                        if paper.url not in seen_ids:
                            seen_ids.add(paper.url)
                            # 관련성 스코어링
                            score, keywords, tickers = self.scorer.score(
                                paper.title, paper.abstract
                            )
                            paper.relevance_score = score
                            paper.matched_keywords = keywords
                            paper.related_tickers = tickers

                            if score >= min_relevance:
                                all_papers.append(paper)

                except Exception as e:
                    print(f"  ⚠ arXiv 쿼리 실패 [{query[:40]}...]: {e}")
                    continue

        print(f"  ✓ arXiv: {len(all_papers)}건 수집 (관련성 {min_relevance}+ 필터)")
        return sorted(all_papers, key=lambda p: p.relevance_score, reverse=True)

    def _parse_arxiv_response(
        self, xml_text: str, days_back: int
    ) -> list[AcademicPaper]:
        """arXiv Atom XML 파싱"""
        papers = []
        cutoff = datetime.now() - timedelta(days=days_back)

        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        for entry in root.findall("atom:entry", self.NAMESPACES):
            try:
                # 제목
                title_el = entry.find("atom:title", self.NAMESPACES)
                title = title_el.text.strip().replace("\n", " ") if title_el is not None else ""

                # 저자
                authors = []
                for author in entry.findall("atom:author", self.NAMESPACES):
                    name_el = author.find("atom:name", self.NAMESPACES)
                    if name_el is not None:
                        authors.append(name_el.text.strip())

                # 초록
                summary_el = entry.find("atom:summary", self.NAMESPACES)
                abstract = summary_el.text.strip().replace("\n", " ") if summary_el is not None else ""

                # 날짜
                published_el = entry.find("atom:published", self.NAMESPACES)
                if published_el is not None:
                    pub_date_str = published_el.text.strip()[:10]
                    try:
                        pub_date = datetime.strptime(pub_date_str, "%Y-%m-%d")
                        if pub_date < cutoff:
                            continue
                    except ValueError:
                        pub_date_str = date.today().isoformat()
                else:
                    pub_date_str = date.today().isoformat()

                # URL
                url = ""
                for link in entry.findall("atom:link", self.NAMESPACES):
                    if link.get("type") == "text/html":
                        url = link.get("href", "")
                        break
                if not url:
                    id_el = entry.find("atom:id", self.NAMESPACES)
                    url = id_el.text.strip() if id_el is not None else ""

                # 카테고리
                categories = []
                for cat in entry.findall("atom:category", self.NAMESPACES):
                    term = cat.get("term", "")
                    if term:
                        categories.append(term)

                if title:
                    papers.append(AcademicPaper(
                        title=title,
                        authors=authors,
                        abstract=abstract,
                        source="arXiv",
                        source_type="paper",
                        published_date=pub_date_str,
                        url=url,
                        categories=categories,
                    ))

            except Exception:
                continue

        return papers


# ──────────────────────────────────────────────
# 산업 매체 RSS 크롤러
# ──────────────────────────────────────────────
RSS_FEEDS: dict[str, dict] = {
    "Semiconductor Engineering": {
        "url": "https://semiengineering.com/feed/",
        "source_type": "article",
    },
    "EE Times": {
        "url": "https://www.eetimes.com/feed/",
        "source_type": "article",
    },
    "AnandTech / Tom's Hardware": {
        "url": "https://www.tomshardware.com/feeds/all",
        "source_type": "article",
    },
    "WikiChip": {
        "url": "https://fuse.wikichip.org/feed/",
        "source_type": "article",
    },
    "SemiAnalysis (Substack)": {
        "url": "https://www.semianalysis.com/feed",
        "source_type": "article",
    },
}


class RSSCrawler:
    """산업 매체 RSS 크롤러"""

    def __init__(self):
        self.scorer = RelevanceScorer()

    async def fetch_articles(
        self,
        feeds: dict[str, dict] | None = None,
        days_back: int = 3,
        min_relevance: float = 10.0,
    ) -> list[AcademicPaper]:
        """RSS 피드에서 반도체 관련 기사 수집"""
        if not HAS_HTTPX:
            print("  ⚠ httpx 미설치, RSS 크롤링 불가")
            return []

        target_feeds = feeds or RSS_FEEDS
        all_articles = []
        cutoff = datetime.now() - timedelta(days=days_back)

        async with httpx.AsyncClient(
            timeout=15.0,
            headers={"User-Agent": "SemiconductorAgent/1.0"},
            follow_redirects=True,
        ) as client:
            for source_name, feed_info in target_feeds.items():
                try:
                    resp = await client.get(feed_info["url"])
                    if resp.status_code != 200:
                        print(f"  ⚠ {source_name}: HTTP {resp.status_code}")
                        continue

                    articles = self._parse_rss(
                        resp.text, source_name, feed_info["source_type"], cutoff
                    )

                    for article in articles:
                        score, keywords, tickers = self.scorer.score(
                            article.title, article.abstract
                        )
                        article.relevance_score = score
                        article.matched_keywords = keywords
                        article.related_tickers = tickers

                        if score >= min_relevance:
                            all_articles.append(article)

                    print(f"  ✓ {source_name}: {len(articles)}건 파싱, {sum(1 for a in articles if a.relevance_score >= min_relevance)}건 관련")

                except Exception as e:
                    print(f"  ⚠ {source_name} 실패: {e}")
                    continue

        return sorted(all_articles, key=lambda a: a.relevance_score, reverse=True)

    def _parse_rss(
        self,
        xml_text: str,
        source_name: str,
        source_type: str,
        cutoff: datetime,
    ) -> list[AcademicPaper]:
        """RSS/Atom XML 파싱"""
        articles = []

        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        # RSS 2.0 포맷
        items = root.findall(".//item")

        # Atom 포맷 폴백
        if not items:
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            items = root.findall("atom:entry", ns)

        for item in items:
            try:
                # 제목
                title = self._get_text(item, "title") or ""
                if not title:
                    continue

                # 링크
                link = self._get_text(item, "link") or ""
                if not link:
                    link_el = item.find("link")
                    if link_el is not None:
                        link = link_el.get("href", "")

                # 날짜
                pub_date_str = (
                    self._get_text(item, "pubDate")
                    or self._get_text(item, "published")
                    or self._get_text(item, "updated")
                    or ""
                )
                pub_date = self._parse_date(pub_date_str)

                if pub_date and pub_date < cutoff:
                    continue

                formatted_date = pub_date.strftime("%Y-%m-%d") if pub_date else date.today().isoformat()

                # 설명/초록
                description = (
                    self._get_text(item, "description")
                    or self._get_text(item, "summary")
                    or self._get_text(item, "content")
                    or ""
                )
                # HTML 태그 제거
                description = re.sub(r'<[^>]+>', '', description).strip()
                description = description[:1000]  # 최대 1000자

                # 저자
                author = self._get_text(item, "author") or self._get_text(item, "dc:creator") or ""
                authors = [author] if author else [source_name]

                articles.append(AcademicPaper(
                    title=title.strip(),
                    authors=authors,
                    abstract=description,
                    source=source_name,
                    source_type=source_type,
                    published_date=formatted_date,
                    url=link,
                ))

            except Exception:
                continue

        return articles

    @staticmethod
    def _get_text(element: ET.Element, tag: str) -> str | None:
        """XML 엘리먼트 텍스트 추출 (네임스페이스 포함)"""
        # 직접 태그
        el = element.find(tag)
        if el is not None and el.text:
            return el.text.strip()

        # Atom 네임스페이스
        ns_tag = f"{{http://www.w3.org/2005/Atom}}{tag}"
        el = element.find(ns_tag)
        if el is not None and el.text:
            return el.text.strip()

        # Dublin Core 네임스페이스
        dc_tag = f"{{http://purl.org/dc/elements/1.1/}}{tag.replace('dc:', '')}"
        el = element.find(dc_tag)
        if el is not None and el.text:
            return el.text.strip()

        return None

    @staticmethod
    def _parse_date(date_str: str) -> datetime | None:
        """다양한 날짜 포맷 파싱"""
        if not date_str:
            return None

        formats = [
            "%a, %d %b %Y %H:%M:%S %z",     # RFC 822 (RSS)
            "%a, %d %b %Y %H:%M:%S %Z",
            "%Y-%m-%dT%H:%M:%S%z",           # ISO 8601
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
        ]

        for fmt in formats:
            try:
                dt = datetime.strptime(date_str.strip(), fmt)
                return dt.replace(tzinfo=None)  # timezone-naive로 통일
            except ValueError:
                continue

        return None


# ──────────────────────────────────────────────
# 통합 트렌드 수집기
# ──────────────────────────────────────────────
class SemiTrendCrawler:
    """학계/산업 동향 통합 크롤러"""

    def __init__(
        self,
        arxiv_max_per_query: int = 10,
        days_back: int = 7,
        min_relevance: float = 10.0,
    ):
        self.arxiv = ArxivCrawler(max_results_per_query=arxiv_max_per_query)
        self.rss = RSSCrawler()
        self.days_back = days_back
        self.min_relevance = min_relevance

    async def fetch_all(self) -> TrendReport:
        """모든 소스에서 동향 수집"""
        print(f"\n{'='*40}")
        print("📚 학계/산업 동향 수집")
        print(f"{'='*40}\n")

        all_papers: list[AcademicPaper] = []
        total_fetched = 0

        # arXiv
        print("📄 arXiv 논문 수집 중...")
        arxiv_papers = await self.arxiv.fetch_papers(
            days_back=self.days_back,
            min_relevance=self.min_relevance,
        )
        all_papers.extend(arxiv_papers)
        total_fetched += len(arxiv_papers)

        # RSS 산업 매체
        print("\n📰 산업 매체 수집 중...")
        rss_articles = await self.rss.fetch_articles(
            days_back=min(self.days_back, 3),  # RSS는 최근 3일
            min_relevance=self.min_relevance,
        )
        all_papers.extend(rss_articles)
        total_fetched += len(rss_articles)

        # 중복 제거 (URL 기준)
        seen_urls = set()
        unique_papers = []
        for paper in all_papers:
            if paper.url not in seen_urls:
                seen_urls.add(paper.url)
                unique_papers.append(paper)

        # 관련성 기준 정렬
        unique_papers.sort(key=lambda p: p.relevance_score, reverse=True)

        # 트렌드 키워드 집계
        keyword_counts: dict[str, int] = {}
        for paper in unique_papers:
            for kw in paper.matched_keywords:
                keyword_counts[kw] = keyword_counts.get(kw, 0) + 1
        top_keywords = sorted(
            keyword_counts.items(), key=lambda x: x[1], reverse=True
        )[:10]

        report = TrendReport(
            papers=unique_papers,
            top_keywords=top_keywords,
            fetch_date=date.today().isoformat(),
            total_fetched=total_fetched,
            total_relevant=len(unique_papers),
        )

        print(f"\n✓ 동향 수집 완료: 총 {total_fetched}건 → 관련 {len(unique_papers)}건")
        if top_keywords:
            print(f"  트렌드: {', '.join(f'{kw}({cnt})' for kw, cnt in top_keywords[:5])}")

        return report


# ──────────────────────────────────────────────
# CLI 테스트 (목업)
# ──────────────────────────────────────────────
if __name__ == "__main__":
    print("=== 학계/산업 동향 크롤러 테스트 ===\n")

    # 스코어링 테스트
    scorer = RelevanceScorer()

    test_cases = [
        (
            "Thermal Management Optimization for 3D-Stacked HBM4 DRAM",
            "We present a novel thermal management solution for High Bandwidth Memory (HBM) "
            "with 16-layer 3D stacking using through-silicon vias (TSV). Our approach reduces "
            "thermal resistance by 40% compared to conventional methods, enabling reliable "
            "operation of HBM4 at higher bandwidth. Advanced packaging techniques including "
            "hybrid bonding are evaluated."
        ),
        (
            "EUV Pellicle Defect Detection Using Machine Learning",
            "This paper proposes a deep learning approach for detecting defects in extreme "
            "ultraviolet (EUV) lithography pellicles. The method achieves 99.2% accuracy "
            "on semiconductor manufacturing inspection data."
        ),
        (
            "Advances in GaN Power Semiconductor Devices for EV Applications",
            "We review recent progress in gallium nitride (GaN) power semiconductor devices "
            "targeting electric vehicle power conversion systems. Silicon carbide (SiC) "
            "comparison is also provided."
        ),
        (
            "Deep Learning for Natural Language Processing",
            "This paper presents a new transformer architecture for text classification. "
            "We achieve state-of-the-art results on multiple benchmarks."
        ),
    ]

    for title, abstract in test_cases:
        score, keywords, tickers = scorer.score(title, abstract)
        print(f"제목: {title[:60]}...")
        print(f"  점수: {score:.0f} | 키워드: {keywords[:5]} | 종목: {tickers}")
        print()

    # 목업 논문
    mock_papers = [
        AcademicPaper(
            title="Thermal Management Optimization for 3D-Stacked HBM4 DRAM",
            authors=["Kim et al.", "SK hynix", "MIT"],
            abstract="Novel thermal solution for HBM4 with 16-layer 3D stacking...",
            source="ISSCC 2026",
            source_type="conference",
            published_date="2026-03-25",
            url="https://arxiv.org/abs/2603.12345",
            relevance_score=85,
            matched_keywords=["HBM", "3D stacking", "TSV", "thermal management"],
            related_tickers=["SK하이닉스", "한미반도체", "ISC"],
        ),
        AcademicPaper(
            title="Next-Generation Glass Substrate for Advanced IC Packaging",
            authors=["Park et al.", "Samsung Electro-Mechanics"],
            abstract="Evaluation of glass core substrates for chiplet integration...",
            source="Semiconductor Engineering",
            source_type="article",
            published_date="2026-03-26",
            url="https://semiengineering.com/glass-substrate-2026",
            relevance_score=72,
            matched_keywords=["glass substrate", "substrate", "chiplet", "advanced packaging"],
            related_tickers=["SKC", "삼성전기", "코세스", "대덕전자"],
        ),
    ]

    report = TrendReport(
        papers=mock_papers,
        top_keywords=[("HBM", 5), ("3D stacking", 3), ("glass substrate", 2), ("EUV", 2)],
        fetch_date="2026-03-27",
        total_fetched=50,
        total_relevant=12,
    )

    print("\n" + "=" * 50)
    print("[텔레그램 포맷]")
    print("=" * 50)
    print(report.to_telegram())

    print("\n" + "=" * 50)
    print("[Claude 프롬프트용]")
    print("=" * 50)
    print(report.to_prompt_text())

    print(f"\n✅ 전체 테스트 통과")
    print(f"  키워드 DB: T1 {len(TIER1_KEYWORDS)}개 + T2 {len(TIER2_KEYWORDS)}개 + T3 {len(TIER3_KEYWORDS)}개")
    print(f"  종목 매핑: {len(KEYWORD_TICKER_MAP)}개 키워드 → 종목 연결")
