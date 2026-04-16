"""
SQLite 데이터베이스 매니저
- 일별 시세 저장/조회
- 테마별 히스토리
- 이벤트 로그
- 전일 대비 변화 추적
"""

import sqlite3
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
from contextlib import contextmanager


class SemiconductorDB:
    """반도체 에이전트 로컬 DB"""

    def __init__(self, db_path: str = "semiconductor_agent.db"):
        self.db_path = Path(db_path)
        self._init_tables()

    @contextmanager
    def _get_conn(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_tables(self):
        with self._get_conn() as conn:
            conn.executescript("""
                -- 종목 마스터
                CREATE TABLE IF NOT EXISTS stocks (
                    code        TEXT PRIMARY KEY,
                    name        TEXT NOT NULL,
                    themes      TEXT,           -- JSON array of theme names
                    sector      TEXT,
                    is_active   INTEGER DEFAULT 1,
                    updated_at  TEXT DEFAULT (datetime('now', 'localtime'))
                );

                -- 일별 시세
                CREATE TABLE IF NOT EXISTS daily_prices (
                    code        TEXT NOT NULL,
                    trade_date  TEXT NOT NULL,   -- YYYY-MM-DD
                    open_price  INTEGER,
                    high        INTEGER,
                    low         INTEGER,
                    close       INTEGER NOT NULL,
                    volume      INTEGER,
                    change_val  INTEGER,         -- 전일 대비 (원)
                    change_pct  REAL,            -- 등락률 (%)
                    market_cap  INTEGER,         -- 시가총액 (억원)
                    foreign_net INTEGER,         -- 외국인 순매수 (원)
                    inst_net    INTEGER,         -- 기관 순매수 (원)
                    created_at  TEXT DEFAULT (datetime('now', 'localtime')),
                    PRIMARY KEY (code, trade_date),
                    FOREIGN KEY (code) REFERENCES stocks(code)
                );

                -- 테마별 일별 집계
                CREATE TABLE IF NOT EXISTS theme_daily (
                    theme_name  TEXT NOT NULL,
                    trade_date  TEXT NOT NULL,
                    avg_change  REAL,            -- 평균 등락률
                    top_gainer  TEXT,            -- 최고 상승 종목코드
                    top_loser   TEXT,            -- 최대 하락 종목코드
                    stock_count INTEGER,
                    is_trending INTEGER DEFAULT 0,
                    created_at  TEXT DEFAULT (datetime('now', 'localtime')),
                    PRIMARY KEY (theme_name, trade_date)
                );

                -- 이벤트 로그 (이벤트 드리븐 분석용)
                CREATE TABLE IF NOT EXISTS events (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_date  TEXT NOT NULL,
                    event_type  TEXT NOT NULL,   -- 'target_change', 'disclosure', 'news', 'price_alert'
                    stock_code  TEXT,
                    title       TEXT NOT NULL,
                    content     TEXT,
                    source      TEXT,
                    url         TEXT,
                    is_processed INTEGER DEFAULT 0,
                    created_at  TEXT DEFAULT (datetime('now', 'localtime'))
                );

                -- 글로벌 벤치마크 일별
                CREATE TABLE IF NOT EXISTS global_benchmarks (
                    trade_date  TEXT PRIMARY KEY,
                    sox_close   REAL,
                    sox_change  REAL,
                    usd_krw     REAL,
                    wti         REAL,
                    us10y       REAL,
                    snapshot    TEXT,            -- 전체 스냅샷 JSON
                    created_at  TEXT DEFAULT (datetime('now', 'localtime'))
                );

                -- 학계/산업 동향
                CREATE TABLE IF NOT EXISTS academic_trends (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    digest_date TEXT NOT NULL,
                    title       TEXT NOT NULL,
                    source      TEXT,
                    published   TEXT,
                    url         TEXT,
                    content_type TEXT,           -- paper / article
                    relevance   REAL,
                    keywords    TEXT,            -- JSON array
                    ai_summary  TEXT,
                    impact      TEXT,
                    stocks      TEXT,            -- JSON array
                    created_at  TEXT DEFAULT (datetime('now', 'localtime'))
                );

                -- 레포트 아카이브
                CREATE TABLE IF NOT EXISTS reports (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_date TEXT NOT NULL UNIQUE,
                    content     TEXT NOT NULL,   -- 전체 레포트 텍스트
                    summary     TEXT,            -- 텔레그램 요약본
                    metadata    TEXT,            -- JSON (토큰 사용량, 생성 시간 등)
                    created_at  TEXT DEFAULT (datetime('now', 'localtime'))
                );

                -- 인덱스
                CREATE INDEX IF NOT EXISTS idx_prices_date ON daily_prices(trade_date);
                CREATE INDEX IF NOT EXISTS idx_prices_code ON daily_prices(code);
                CREATE INDEX IF NOT EXISTS idx_events_date ON events(event_date);
                CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
                CREATE INDEX IF NOT EXISTS idx_theme_date ON theme_daily(trade_date);
            """)

    # ──────────────────────────────────────────
    # 종목 마스터 관리
    # ──────────────────────────────────────────
    def upsert_stock(self, code: str, name: str, themes: list[str], sector: str = ""):
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO stocks (code, name, themes, sector)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    name = excluded.name,
                    themes = excluded.themes,
                    sector = excluded.sector,
                    updated_at = datetime('now', 'localtime')
            """, (code, name, json.dumps(themes, ensure_ascii=False), sector))

    def sync_stock_master(self, themes_dict: dict[str, list[tuple[str, str]]]):
        """stock_master.py의 테마 딕셔너리를 DB에 동기화"""
        # 종목별 소속 테마 집계
        stock_themes: dict[str, tuple[str, list[str]]] = {}
        for theme_name, stocks in themes_dict.items():
            for code, name in stocks:
                if code not in stock_themes:
                    stock_themes[code] = (name, [])
                stock_themes[code][1].append(theme_name)

        for code, (name, themes) in stock_themes.items():
            self.upsert_stock(code, name, themes)

        print(f"✓ {len(stock_themes)}개 종목 DB 동기화 완료")

    # ──────────────────────────────────────────
    # 일별 시세 저장/조회
    # ──────────────────────────────────────────
    def save_daily_prices(self, prices: list[dict]):
        """
        일별 시세 벌크 저장
        prices: [{"code", "trade_date", "close", "change_val", "change_pct", "volume", ...}]
        """
        with self._get_conn() as conn:
            conn.executemany("""
                INSERT OR REPLACE INTO daily_prices
                (code, trade_date, open_price, high, low, close, volume,
                 change_val, change_pct, market_cap, foreign_net, inst_net)
                VALUES
                (:code, :trade_date, :open_price, :high, :low, :close, :volume,
                 :change_val, :change_pct, :market_cap, :foreign_net, :inst_net)
            """, [
                {
                    "code": p.get("code"),
                    "trade_date": p.get("trade_date", date.today().isoformat()),
                    "open_price": p.get("open_price") or p.get("open"),
                    "high": p.get("high"),
                    "low": p.get("low"),
                    "close": p.get("close") or p.get("price"),
                    "volume": p.get("volume", 0),
                    "change_val": p.get("change_val") or p.get("change"),
                    "change_pct": p.get("change_pct"),
                    "market_cap": p.get("market_cap"),
                    "foreign_net": p.get("foreign_net"),
                    "inst_net": p.get("inst_net"),
                }
                for p in prices
            ])
        print(f"✓ {len(prices)}건 시세 저장 완료")

    def get_prices_by_date(self, trade_date: str) -> list[dict]:
        """특정 날짜의 전체 시세"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT dp.*, s.name, s.themes
                FROM daily_prices dp
                JOIN stocks s ON dp.code = s.code
                WHERE dp.trade_date = ?
                ORDER BY dp.change_pct DESC
            """, (trade_date,)).fetchall()
            return [dict(r) for r in rows]

    def get_stock_history(
        self, code: str, days: int = 20
    ) -> list[dict]:
        """특정 종목의 최근 N일 시세 히스토리"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM daily_prices
                WHERE code = ?
                ORDER BY trade_date DESC
                LIMIT ?
            """, (code, days)).fetchall()
            return [dict(r) for r in rows]

    def get_price_alerts(
        self, trade_date: str, threshold_pct: float = 5.0
    ) -> list[dict]:
        """급등락 종목 (이벤트 탐지용)"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT dp.*, s.name, s.themes
                FROM daily_prices dp
                JOIN stocks s ON dp.code = s.code
                WHERE dp.trade_date = ?
                  AND ABS(dp.change_pct) >= ?
                ORDER BY ABS(dp.change_pct) DESC
            """, (trade_date, threshold_pct)).fetchall()
            return [dict(r) for r in rows]

    # ──────────────────────────────────────────
    # 테마별 일별 집계
    # ──────────────────────────────────────────
    def save_theme_daily(self, theme_results: list[dict]):
        """테마별 일별 집계 저장"""
        with self._get_conn() as conn:
            conn.executemany("""
                INSERT OR REPLACE INTO theme_daily
                (theme_name, trade_date, avg_change, top_gainer, top_loser,
                 stock_count, is_trending)
                VALUES (:theme_name, :trade_date, :avg_change, :top_gainer,
                        :top_loser, :stock_count, :is_trending)
            """, theme_results)

    def get_theme_history(self, theme_name: str, days: int = 10) -> list[dict]:
        """테마 히스토리 (트렌드 분석용)"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM theme_daily
                WHERE theme_name = ?
                ORDER BY trade_date DESC
                LIMIT ?
            """, (theme_name, days)).fetchall()
            return [dict(r) for r in rows]

    def get_trending_themes(self, trade_date: str) -> list[dict]:
        """트렌딩 테마 조회"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM theme_daily
                WHERE trade_date = ? AND is_trending = 1
                ORDER BY ABS(avg_change) DESC
            """, (trade_date,)).fetchall()
            return [dict(r) for r in rows]

    # ──────────────────────────────────────────
    # 이벤트 로그
    # ──────────────────────────────────────────
    def add_event(
        self,
        event_type: str,
        title: str,
        content: str = "",
        stock_code: str = "",
        source: str = "",
        url: str = "",
        event_date: str = "",
    ) -> int:
        if not event_date:
            event_date = date.today().isoformat()

        with self._get_conn() as conn:
            cursor = conn.execute("""
                INSERT INTO events (event_date, event_type, stock_code, title, content, source, url)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (event_date, event_type, stock_code, title, content, source, url))
            return cursor.lastrowid

    def get_events_by_date(self, event_date: str) -> list[dict]:
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM events WHERE event_date = ?
                ORDER BY created_at DESC
            """, (event_date,)).fetchall()
            return [dict(r) for r in rows]

    # ──────────────────────────────────────────
    # 글로벌 벤치마크
    # ──────────────────────────────────────────
    def save_global_benchmark(
        self,
        trade_date: str,
        sox_close: float | None = None,
        sox_change: float | None = None,
        usd_krw: float | None = None,
        wti: float | None = None,
        us10y: float | None = None,
        snapshot_json: str = "{}",
    ):
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO global_benchmarks
                (trade_date, sox_close, sox_change, usd_krw, wti, us10y, snapshot)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (trade_date, sox_close, sox_change, usd_krw, wti, us10y, snapshot_json))

    def get_global_benchmark(self, trade_date: str) -> Optional[dict]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM global_benchmarks WHERE trade_date = ?",
                (trade_date,),
            ).fetchone()
            return dict(row) if row else None

    def get_sox_history(self, days: int = 20) -> list[dict]:
        """SOX 지수 히스토리"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT trade_date, sox_close, sox_change, usd_krw, wti
                FROM global_benchmarks
                ORDER BY trade_date DESC
                LIMIT ?
            """, (days,)).fetchall()
            return [dict(r) for r in rows]

    # ──────────────────────────────────────────
    # 학계/산업 동향
    # ──────────────────────────────────────────
    def save_trends(self, records: list[dict]):
        """동향 벌크 저장"""
        with self._get_conn() as conn:
            conn.executemany("""
                INSERT INTO academic_trends
                (digest_date, title, source, published, url, content_type,
                 relevance, keywords, ai_summary, impact, stocks)
                VALUES (:digest_date, :title, :source, :published, :url,
                        :content_type, :relevance_score, :matched_keywords,
                        :ai_summary, :industry_impact, :related_stocks)
            """, records)
        print(f"✓ 동향 {len(records)}건 DB 저장")

    def get_trends_by_date(self, digest_date: str) -> list[dict]:
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM academic_trends
                WHERE digest_date = ?
                ORDER BY relevance DESC
            """, (digest_date,)).fetchall()
            return [dict(r) for r in rows]

    # ──────────────────────────────────────────
    # 레포트 아카이브
    # ──────────────────────────────────────────
    def save_report(self, report_date: str, content: str, summary: str = "", metadata: dict = None):
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO reports (report_date, content, summary, metadata)
                VALUES (?, ?, ?, ?)
            """, (
                report_date,
                content,
                summary,
                json.dumps(metadata or {}, ensure_ascii=False),
            ))

    def get_report(self, report_date: str) -> Optional[dict]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE report_date = ?", (report_date,)
            ).fetchone()
            return dict(row) if row else None

    # ──────────────────────────────────────────
    # 유틸리티
    # ──────────────────────────────────────────
    def get_stats(self) -> dict:
        """DB 통계"""
        with self._get_conn() as conn:
            stats = {}
            for table in ["stocks", "daily_prices", "theme_daily", "events", "reports"]:
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                stats[table] = count

            latest = conn.execute(
                "SELECT MAX(trade_date) FROM daily_prices"
            ).fetchone()[0]
            stats["latest_date"] = latest

            return stats


# ──────────────────────────────────────────────
# CLI 테스트
# ──────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    sys.path.insert(0, "/home/claude/semiconductor_agent")
    from config.stock_master import FIXED_THEMES, DYNAMIC_THEMES

    db = SemiconductorDB("test_semiconductor.db")

    # 종목 마스터 동기화
    all_themes = {**FIXED_THEMES, **DYNAMIC_THEMES}
    db.sync_stock_master(all_themes)

    # DB 통계 확인
    stats = db.get_stats()
    print(f"\n📊 DB 통계: {stats}")
