"""
shared/utils.py
날짜 처리, 로깅 설정, 파일 경로, 기타 공통 유틸리티
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

# ──────────────────────────────────────────────
# 프로젝트 루트 경로
# ──────────────────────────────────────────────

PROJECT_ROOT = Path(__file__).resolve().parent.parent   # investment_agents/
OUTPUTS_DIR  = PROJECT_ROOT / "outputs"
LOGS_DIR     = PROJECT_ROOT / "logs"


# ──────────────────────────────────────────────
# 로깅 설정
# ──────────────────────────────────────────────

_FORMATTER = logging.Formatter(
    fmt="[%(asctime)s] %(levelname)-8s %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """에이전트별 로거를 반환한다. 이미 핸들러가 설정된 경우 재사용."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(level)

    # 콘솔 핸들러
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(_FORMATTER)
    logger.addHandler(ch)

    # 파일 핸들러 (logs/{name}.log)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(LOGS_DIR / f"{name}.log", encoding="utf-8")
    fh.setFormatter(_FORMATTER)
    logger.addHandler(fh)

    logger.propagate = False
    return logger


# ──────────────────────────────────────────────
# 날짜 유틸리티
# ──────────────────────────────────────────────

def today_str() -> str:
    """오늘 날짜 YYYY-MM-DD 문자열."""
    return date.today().isoformat()


def now_iso() -> str:
    """현재 UTC 타임스탬프 ISO 8601 문자열."""
    return datetime.utcnow().isoformat()


def week_label(ref: Optional[date] = None) -> str:
    """주간 레이블 YYYY-WNN 형식. e.g. 2026-W14"""
    ref = ref or date.today()
    return f"{ref.year}-W{ref.isocalendar()[1]:02d}"


def month_label(ref: Optional[date] = None) -> str:
    """월간 레이블 YYYY-MM 형식. e.g. 2026-04"""
    ref = ref or date.today()
    return f"{ref.year}-{ref.month:02d}"


def period_label(report_type: str, ref: Optional[date] = None) -> str:
    """report_type에 맞는 기간 레이블 반환."""
    t = report_type.lower()
    if t == "daily":
        return today_str() if ref is None else (ref or date.today()).isoformat()
    elif t == "weekly":
        return week_label(ref)
    elif t == "monthly":
        return month_label(ref)
    else:
        raise ValueError(f"Unknown report_type: {report_type}")


def trading_days_back(n: int, ref: Optional[date] = None) -> list[date]:
    """ref 기준으로 최근 n 영업일 목록 (주말 제외, 공휴일 미포함)."""
    ref = ref or date.today()
    days: list[date] = []
    cursor = ref
    while len(days) < n:
        if cursor.weekday() < 5:  # 0=Mon ... 4=Fri
            days.append(cursor)
        cursor -= timedelta(days=1)
    return days


def last_weekday(ref: Optional[date] = None) -> date:
    """ref 기준 가장 최근 영업일."""
    ref = ref or date.today()
    while ref.weekday() >= 5:
        ref -= timedelta(days=1)
    return ref


# ──────────────────────────────────────────────
# 출력 경로
# ──────────────────────────────────────────────

def get_output_path(
    agent_id: str,
    report_type: str,
    period: Optional[str] = None,
    ext: str = "json",
) -> Path:
    """
    표준 출력 파일 경로를 반환한다.

    examples:
        get_output_path("semiconductor", "daily")
        → outputs/daily/2026-04-01/semiconductor.json

        get_output_path("fx", "weekly", "2026-W14")
        → outputs/weekly/2026-W14/fx.json
    """
    period = period or period_label(report_type)
    t = report_type.lower()
    dir_path = OUTPUTS_DIR / t / period
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path / f"{agent_id}.{ext}"


class _SafeEncoder(json.JSONEncoder):
    """numpy / pandas 타입을 Python 기본 타입으로 변환하는 JSON 인코더."""
    def default(self, obj):
        # numpy 타입 처리
        type_name = type(obj).__name__
        module = getattr(type(obj), "__module__", "")
        if "numpy" in module:
            if hasattr(obj, "item"):          # np.integer, np.floating, np.bool_
                return obj.item()
            if hasattr(obj, "tolist"):        # np.ndarray
                return obj.tolist()
        # pandas Timestamp
        if hasattr(obj, "isoformat"):
            return obj.isoformat()
        # Path
        if isinstance(obj, Path):
            return str(obj)
        return super().default(obj)


def save_report_json(agent_id: str, report_type: str, data: dict) -> Path:
    """AgentReport dict를 JSON 파일로 저장하고 경로를 반환한다."""
    path = get_output_path(agent_id, report_type)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, cls=_SafeEncoder)
    return path


def load_report_json(agent_id: str, report_type: str, period: str) -> Optional[dict]:
    """저장된 JSON 리포트를 로드한다. 없으면 None 반환."""
    path = get_output_path(agent_id, report_type, period)
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def list_reports(report_type: str, period: str) -> list[Path]:
    """특정 기간의 모든 에이전트 JSON 리포트 경로 목록을 반환."""
    dir_path = OUTPUTS_DIR / report_type.lower() / period
    if not dir_path.exists():
        return []
    return sorted(dir_path.glob("*.json"))


# ──────────────────────────────────────────────
# 환경 변수 유틸
# ──────────────────────────────────────────────

def require_env(key: str) -> str:
    """환경 변수를 가져온다. 없으면 RuntimeError 발생."""
    val = os.getenv(key)
    if not val:
        raise RuntimeError(
            f"필수 환경 변수 '{key}'가 설정되지 않았습니다. .env 파일을 확인하세요."
        )
    return val


def get_env(key: str, default: str = "") -> str:
    """환경 변수를 가져온다. 없으면 default 반환."""
    return os.getenv(key, default)


# ──────────────────────────────────────────────
# 텍스트 유틸
# ──────────────────────────────────────────────

def truncate(text: str, max_len: int = 300, suffix: str = "…") -> str:
    """텍스트를 max_len 이하로 자른다."""
    if len(text) <= max_len:
        return text
    return text[: max_len - len(suffix)] + suffix


def fmt_number(value: float, decimals: int = 2) -> str:
    """숫자를 읽기 좋은 문자열로 변환. e.g. 1234567.8 → '1,234,567.80'"""
    return f"{value:,.{decimals}f}"


def fmt_pct(value: float, decimals: int = 2) -> str:
    """비율을 퍼센트 문자열로 변환. e.g. 0.0523 → '+5.23%'"""
    sign = "+" if value >= 0 else ""
    return f"{sign}{value * 100:.{decimals}f}%"
