"""
layer1_agents/fx/collectors/chart_generator.py
환율 차트 생성 — 1년 주간 추이 (상단) + 최근 90일 일간 줌인 (하단)
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("agent.fx.chart")

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    import matplotlib.ticker as mticker
    import pandas as pd
    import yfinance as yf
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False
    logger.warning("matplotlib/yfinance 미설치 — 차트 생성 비활성화")

from layer1_agents.fx.config.fx_config import CURRENCY_PAIRS, INDICES, CHART_COLORS

# ── 한글 폰트 설정 ────────────────────────────────────────────────
if HAS_MATPLOTLIB:
    for _font in ["Malgun Gothic", "AppleGothic", "NanumGothic", "DejaVu Sans"]:
        try:
            matplotlib.rcParams["font.family"] = _font
            break
        except Exception:
            continue
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["figure.facecolor"] = "#1e293b"
    matplotlib.rcParams["axes.facecolor"]   = "#0f172a"
    matplotlib.rcParams["axes.edgecolor"]   = "#334155"
    matplotlib.rcParams["text.color"]       = "#e2e8f0"
    matplotlib.rcParams["axes.labelcolor"]  = "#94a3b8"
    matplotlib.rcParams["xtick.color"]      = "#94a3b8"
    matplotlib.rcParams["ytick.color"]      = "#94a3b8"
    matplotlib.rcParams["grid.color"]       = "#334155"


class ChartGenerator:

    def __init__(self, output_dir: Optional[Path] = None):
        self.output_dir = output_dir or Path("outputs/fx/charts")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def generate_all_async(self) -> list[Path]:
        if not HAS_MATPLOTLIB:
            return []
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._generate_all_sync)

    def _generate_all_sync(self) -> list[Path]:
        paths = []
        # 주요 통화쌍 개별 차트
        priority = ["USD/KRW", "USD/JPY", "EUR/USD", "USD/CNY"]
        for pair in priority:
            if pair in CURRENCY_PAIRS:
                p = self._dual_panel_chart(pair, CURRENCY_PAIRS[pair])
                if p:
                    paths.append(p)
        # 나머지 통화쌍
        for pair, ticker in CURRENCY_PAIRS.items():
            if pair not in priority:
                p = self._dual_panel_chart(pair, ticker)
                if p:
                    paths.append(p)
        # DXY
        p = self._dual_panel_chart("DXY", INDICES["DXY"])
        if p:
            paths.append(p)
        # 비교 오버뷰 (정규화 % 변화)
        ov = self._normalized_overview_chart()
        if ov:
            paths.append(ov)
        logger.info(f"차트 {len(paths)}개 생성 완료")
        return paths

    # ── 데이터 수집 ──────────────────────────────────────────────

    def _fetch(self, ticker: str, period: str, interval: str) -> Optional[pd.Series]:
        """yfinance에서 종가 시리즈 반환."""
        try:
            tk = yf.Ticker(ticker)
            hist = tk.history(period=period, interval=interval)
            if hist.empty:
                return None
            return hist["Close"].dropna()
        except Exception as e:
            logger.warning(f"데이터 수집 실패 ({ticker}, {period}, {interval}): {e}")
            return None

    # ── 2단 패널 차트 ────────────────────────────────────────────

    def _dual_panel_chart(self, name: str, ticker: str) -> Optional[Path]:
        """
        상단: 1년 주간 종가 추이 (절대값, y축 범위 타이트하게)
        하단: 최근 90일 일간 종가 (움직임 잘 보이도록 ylim 타이트)
        """
        try:
            weekly = self._fetch(ticker, "1y", "1wk")
            daily  = self._fetch(ticker, "3mo", "1d")

            if weekly is None and daily is None:
                return None

            fig, (ax1, ax2) = plt.subplots(
                2, 1, figsize=(10, 6),
                gridspec_kw={"height_ratios": [3, 2], "hspace": 0.08},
            )
            color = CHART_COLORS.get(name, "#4A90D9")

            # ── 상단: 1년 주간 ──────────────────────────────
            if weekly is not None and len(weekly) >= 2:
                ax1.plot(weekly.index, weekly.values, color=color,
                         linewidth=1.6, marker="o", markersize=3, markerfacecolor=color)
                ax1.fill_between(weekly.index, weekly.values,
                                 weekly.values.min(), alpha=0.12, color=color)
                _set_tight_ylim(ax1, weekly.values)
                ax1.xaxis.set_major_formatter(mdates.DateFormatter("%y.%m"))
                ax1.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
                ax1.yaxis.set_major_formatter(mticker.FuncFormatter(
                    lambda x, _: f"{x:,.2f}" if x < 10 else f"{x:,.0f}"
                ))
                ax1.set_title(f"{name}  —  1년 주간 추이", fontsize=12, pad=10,
                              color="#e2e8f0", fontweight="bold")
                ax1.tick_params(labelbottom=False)
                ax1.grid(axis="y", linestyle="--", alpha=0.3)
                ax1.spines[["top", "right"]].set_visible(False)
                # 1년 변화율 표시
                chg = (weekly.iloc[-1] - weekly.iloc[0]) / weekly.iloc[0] * 100
                chg_color = "#22c55e" if chg >= 0 else "#ef4444"
                ax1.annotate(
                    f"1Y {chg:+.1f}%",
                    xy=(weekly.index[-1], weekly.iloc[-1]),
                    xytext=(-48, 8), textcoords="offset points",
                    fontsize=9, color=chg_color, fontweight="bold",
                )

            # ── 하단: 최근 90일 ─────────────────────────────
            if daily is not None and len(daily) >= 5:
                ax2.plot(daily.index, daily.values, color=color,
                         linewidth=1.4, marker="o", markersize=2, markerfacecolor=color)
                ax2.fill_between(daily.index, daily.values,
                                 daily.values.min(), alpha=0.10, color=color)
                _set_tight_ylim(ax2, daily.values, margin=0.15)
                ax2.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
                ax2.xaxis.set_major_locator(mdates.WeekdayLocator(interval=2))
                ax2.yaxis.set_major_formatter(mticker.FuncFormatter(
                    lambda x, _: f"{x:,.2f}" if x < 10 else f"{x:,.0f}"
                ))
                plt.setp(ax2.xaxis.get_majorticklabels(), rotation=30, ha="right", fontsize=8)
                ax2.set_title("최근 90일 (일간)", fontsize=10, pad=6, color="#94a3b8")
                ax2.grid(axis="y", linestyle="--", alpha=0.3)
                ax2.spines[["top", "right"]].set_visible(False)
                # 최근 변화율
                chg90 = (daily.iloc[-1] - daily.iloc[0]) / daily.iloc[0] * 100
                chg_color = "#22c55e" if chg90 >= 0 else "#ef4444"
                ax2.annotate(
                    f"90D {chg90:+.1f}%",
                    xy=(daily.index[-1], daily.iloc[-1]),
                    xytext=(-48, 8), textcoords="offset points",
                    fontsize=9, color=chg_color, fontweight="bold",
                )

            safe = name.replace("/", "_")
            path = self.output_dir / f"{safe}.png"
            fig.tight_layout()
            fig.savefig(path, dpi=130, bbox_inches="tight",
                        facecolor=fig.get_facecolor())
            plt.close(fig)
            return path
        except Exception as e:
            logger.warning(f"차트 생성 실패 ({name}): {e}")
            return None

    # ── 정규화 비교 오버뷰 ───────────────────────────────────────

    def _normalized_overview_chart(self) -> Optional[Path]:
        """
        주요 4개 통화쌍을 1년 전 = 0% 기준으로 정규화해 한 화면에 비교.
        스케일 차이 문제 없이 상대적 변동 폭을 직관적으로 확인 가능.
        """
        try:
            pairs = ["USD/KRW", "USD/JPY", "EUR/USD", "USD/CNY"]
            tickers = {p: CURRENCY_PAIRS[p] for p in pairs if p in CURRENCY_PAIRS}
            if not tickers:
                return None

            fig, ax = plt.subplots(figsize=(12, 5))

            for name, ticker in tickers.items():
                weekly = self._fetch(ticker, "1y", "1wk")
                if weekly is None or len(weekly) < 4:
                    continue
                normalized = (weekly / weekly.iloc[0] - 1) * 100
                color = CHART_COLORS.get(name, "#4A90D9")
                ax.plot(normalized.index, normalized.values,
                        color=color, linewidth=1.8, label=name)
                # 끝점 레이블
                ax.annotate(
                    f"{name}  {normalized.iloc[-1]:+.1f}%",
                    xy=(normalized.index[-1], normalized.iloc[-1]),
                    xytext=(6, 0), textcoords="offset points",
                    fontsize=8.5, color=color, va="center",
                )

            ax.axhline(0, color="#475569", linewidth=0.8, linestyle="--")
            ax.set_title("주요 환율 비교 — 1년 전 대비 변화율 (%)", fontsize=12,
                         pad=12, color="#e2e8f0", fontweight="bold")
            ax.set_ylabel("변화율 (%)", color="#94a3b8")
            ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:+.1f}%"))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%y.%m"))
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
            plt.xticks(rotation=30, fontsize=8)
            ax.grid(axis="y", linestyle="--", alpha=0.3)
            ax.spines[["top", "right"]].set_visible(False)
            ax.legend(loc="upper left", fontsize=9, framealpha=0.2,
                      facecolor="#1e293b", edgecolor="#334155")

            path = self.output_dir / "overview_normalized.png"
            fig.tight_layout()
            fig.savefig(path, dpi=130, bbox_inches="tight",
                        facecolor=fig.get_facecolor())
            plt.close(fig)
            return path
        except Exception as e:
            logger.warning(f"오버뷰 차트 생성 실패: {e}")
            return None


# ── 유틸 ─────────────────────────────────────────────────────────

def _set_tight_ylim(ax, values, margin: float = 0.08):
    """
    y축 범위를 데이터 실제 범위 기준으로 타이트하게 설정.
    margin: 위아래 여백 비율 (기본 8%)
    """
    vmin, vmax = float(values.min()), float(values.max())
    span = vmax - vmin or abs(vmax) * 0.01 or 1.0
    ax.set_ylim(vmin - span * margin, vmax + span * margin)
