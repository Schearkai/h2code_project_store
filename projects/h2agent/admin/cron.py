"""
# h2agent Cron 解析与触发时间计算 / h2agent cron parsing and slot calculation

纯 Python 5 段 cron（分 时 日 月 周）：支持 * , - /；日与周同时受限时按 OR（标准 crontab 语义）；
基于 zoneinfo 的 IANA 时区；DST 不存在的本地时间跳过，重复的本地时间只取较早一次（只触发一次）；
next_after 返回严格晚于给定时刻的下一个 UTC 时间戳。非法表达式抛出中文可读的 CronError（ValueError）。
Pure-Python 5-field cron (minute hour day-of-month month day-of-week): supports * , - /; day-of-
month and day-of-week combine with OR when both are restricted (standard crontab semantics); IANA
zones via zoneinfo; nonexistent DST wall times are skipped and repeated wall times trigger only
once (the earlier instant). next_after returns the next UTC timestamp strictly after the given
instant. Invalid input raises CronError (a ValueError) with a readable Chinese message. No
third-party dependencies.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Shanghai"
FIELD_LABELS = ("分钟", "小时", "日", "月", "星期")
FIELD_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
# Search up to 8 years so Feb 29 schedules resolve across century gaps (e.g. 2096 -> 2104).
MAX_SEARCH_DAYS = 366 * 8 + 2


class CronError(ValueError):
    """# cron 表达式/时区错误（中文可读）。Cron expression or timezone error with a readable message."""


def resolve_timezone(name: Any) -> ZoneInfo:
    """# 解析 IANA 时区名（空值回退默认时区）；未知时区抛 CronError。Resolve an IANA timezone."""
    raw = str(name or "").strip() or DEFAULT_TIMEZONE
    try:
        return ZoneInfo(raw)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise CronError(f"未知时区：「{raw}」（请使用 IANA 时区名，如 Asia/Shanghai）") from exc


def validate_timezone(name: Any) -> str:
    """# 校验并返回规范时区名（空值回退默认）。Validate a timezone name and return it."""
    raw = str(name or "").strip() or DEFAULT_TIMEZONE
    resolve_timezone(raw)
    return raw


def _parse_number(raw: str, label: str, low: int, high: int) -> int:
    """# 解析字段数字并校验范围。Parse an integer field value and check bounds."""
    if not raw or not raw.isdigit():
        raise CronError(f"cron 的{label}字段无效：「{raw}」（仅支持数字、*、逗号、连字符与斜杠）")
    value = int(raw)
    if value < low or value > high:
        extra = "，0/7 表示周日" if label == "星期" else ""
        raise CronError(f"cron 的{label}字段取值超出范围（{low}-{high}{extra}）：「{raw}」")
    return value


def _parse_field(
    text: str, label: str, low: int, high: int, *, weekday: bool = False
) -> tuple[tuple[int, ...], bool]:
    """# 解析单个 cron 字段（* , - /），返回取值集合与星号标记。Parse one cron field."""
    raw = str(text or "").strip()
    if not raw:
        raise CronError(f"cron 的{label}字段不能为空")
    star = raw.startswith("*")
    values: set[int] = set()
    for part in raw.split(","):
        item = part.strip()
        if not item:
            raise CronError(f"cron 的{label}字段存在空项：「{raw}」")
        base = item
        step = 1
        if "/" in item:
            pieces = item.split("/")
            if len(pieces) != 2 or not pieces[1].strip():
                raise CronError(f"cron 的{label}字段步长无效：「{item}」")
            base = pieces[0].strip()
            step_raw = pieces[1].strip()
            if not step_raw.isdigit() or int(step_raw) <= 0:
                raise CronError(f"cron 的{label}字段步长无效：「{item}」（步长必须为正整数）")
            step = int(step_raw)
            if not base:
                raise CronError(f"cron 的{label}字段无效：「{item}」")
        if base == "*":
            start, end = low, high
        elif "-" in base:
            pieces = base.split("-")
            if len(pieces) != 2:
                raise CronError(f"cron 的{label}字段范围无效：「{item}」")
            start = _parse_number(pieces[0].strip(), label, low, high)
            end = _parse_number(pieces[1].strip(), label, low, high)
            if start > end:
                raise CronError(f"cron 的{label}字段范围无效：「{item}」（起点不能大于终点）")
        else:
            start = _parse_number(base, label, low, high)
            end = high if "/" in item else start
        for value in range(start, end + 1, step):
            values.add(0 if weekday and value == 7 else value)
    if not values:
        raise CronError(f"cron 的{label}字段没有有效取值：「{raw}」")
    return tuple(sorted(values)), star


class CronExpr:
    """# 已解析的 5 段 cron 表达式。Parsed 5-field cron expression."""

    __slots__ = (
        "expression",
        "minutes",
        "hours",
        "days",
        "months",
        "weekdays",
        "dom_star",
        "dow_star",
    )

    def __init__(
        self,
        *,
        expression: str,
        minutes: tuple[int, ...],
        hours: tuple[int, ...],
        days: tuple[int, ...],
        months: tuple[int, ...],
        weekdays: tuple[int, ...],
        dom_star: bool,
        dow_star: bool,
    ) -> None:
        """# 保存解析后的字段集合。Store parsed field sets."""
        self.expression = expression
        self.minutes = minutes
        self.hours = hours
        self.days = days
        self.months = months
        self.weekdays = weekdays
        self.dom_star = dom_star
        self.dow_star = dow_star

    def __repr__(self) -> str:
        """# 调试表示。Debug representation."""
        return f"CronExpr({self.expression!r})"

    def day_matches(self, day: date) -> bool:
        """# 判断某日期是否满足日/周字段（双受限为 OR，否则 AND）。Whether a date matches day fields."""
        dom_ok = day.day in self.days
        dow = (day.weekday() + 1) % 7
        dow_ok = dow in self.weekdays
        if self.dom_star or self.dow_star:
            return dom_ok and dow_ok
        return dom_ok or dow_ok

    def next_after(self, after_ts: float, timezone_name: Any = DEFAULT_TIMEZONE) -> float | None:
        """# 返回严格晚于 after_ts 的下一个触发时间戳；找不到返回 None。Next slot strictly after."""
        zone = resolve_timezone(timezone_name)
        after = float(after_ts)
        after_utc = datetime.fromtimestamp(after, tz=UTC)
        start_local = after_utc.astimezone(zone)
        cursor = start_local.date()
        limit = cursor.toordinal() + MAX_SEARCH_DAYS
        while cursor.toordinal() <= limit:
            if cursor.month in self.months and self.day_matches(cursor):
                for hour in self.hours:
                    for minute in self.minutes:
                        slot = _local_slot(cursor, hour, minute, zone)
                        if slot is not None and slot > after:
                            return slot
            cursor = date.fromordinal(cursor.toordinal() + 1)
        return None


def _local_slot(day: date, hour: int, minute: int, zone: ZoneInfo) -> float | None:
    """# 把本地墙钟时间解析为 UTC 时间戳；DST 不存在返回 None，重复取较早一次。Resolve local wall time."""
    naive = datetime(day.year, day.month, day.day, hour, minute)
    aware = naive.replace(tzinfo=zone, fold=0)
    utc = aware.astimezone(UTC)
    back = utc.astimezone(zone)
    if (
        back.year != naive.year
        or back.month != naive.month
        or back.day != naive.day
        or back.hour != naive.hour
        or back.minute != naive.minute
    ):
        return None
    return utc.timestamp()


def parse(expression: Any) -> CronExpr:
    """# 解析 5 段 cron；非法时抛中文可读的 CronError。Parse a 5-field cron expression."""
    raw = str(expression or "").strip()
    if not raw:
        raise CronError("cron 表达式不能为空")
    parts = raw.split()
    if len(parts) != 5:
        raise CronError(
            f"cron 表达式必须为 5 段（分 时 日 月 周），当前 {len(parts)} 段：「{raw}」"
        )
    parsed: list[tuple[tuple[int, ...], bool]] = []
    for index, text in enumerate(parts):
        label = FIELD_LABELS[index]
        low, high = FIELD_BOUNDS[index]
        parsed.append(_parse_field(text, label, low, high, weekday=index == 4))
    minutes, _ = parsed[0]
    hours, _ = parsed[1]
    days, dom_star = parsed[2]
    months, _ = parsed[3]
    weekdays, dow_star = parsed[4]
    return CronExpr(
        expression=" ".join(parts),
        minutes=minutes,
        hours=hours,
        days=days,
        months=months,
        weekdays=weekdays,
        dom_star=dom_star,
        dow_star=dow_star,
    )


def next_after(expression: Any, timezone_name: Any, after_ts: float) -> float | None:
    """# 解析表达式并返回严格晚于 after_ts 的下一个 UTC 时间戳。Parse and compute next slot."""
    return parse(expression).next_after(after_ts, timezone_name)


def validate_schedule(
    expression: Any, timezone_name: Any = DEFAULT_TIMEZONE, *, after_ts: float | None = None
) -> tuple[CronExpr, str, float | None]:
    """# 校验表达式/时区并在给定时刻求下一槽位（无未来槽位抛错）。Validate a schedule."""
    zone_name = validate_timezone(timezone_name)
    expr = parse(expression)
    reference = float(after_ts) if after_ts is not None else datetime.now(UTC).timestamp()
    nxt = expr.next_after(reference, zone_name)
    if nxt is None:
        raise CronError("cron 表达式在未来没有可触发时间，请检查日期与月份组合")
    return expr, zone_name, nxt


__all__ = [
    "CronError",
    "CronExpr",
    "DEFAULT_TIMEZONE",
    "next_after",
    "parse",
    "resolve_timezone",
    "validate_schedule",
    "validate_timezone",
]
