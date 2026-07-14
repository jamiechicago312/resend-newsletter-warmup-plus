from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable


DEFAULT_NEW_DOMAIN_BASELINE = [
    {"day": 1, "daily_cap": 150, "hourly_cap": None},
    {"day": 2, "daily_cap": 250, "hourly_cap": None},
    {"day": 3, "daily_cap": 400, "hourly_cap": None},
    {"day": 4, "daily_cap": 700, "hourly_cap": 50},
    {"day": 5, "daily_cap": 1_000, "hourly_cap": 75},
    {"day": 6, "daily_cap": 1_500, "hourly_cap": 100},
    {"day": 7, "daily_cap": 2_000, "hourly_cap": 150},
]
DEFAULT_TARGET_DAILY_CAP = 57_000
RESEND_57000_WARMUP_GUIDE = [
    {"day": 1, "daily_cap": 150, "hourly_cap": None},
    {"day": 2, "daily_cap": 250, "hourly_cap": None},
    {"day": 3, "daily_cap": 400, "hourly_cap": None},
    {"day": 4, "daily_cap": 700, "hourly_cap": 50},
    {"day": 5, "daily_cap": 1_000, "hourly_cap": 75},
    {"day": 6, "daily_cap": 1_500, "hourly_cap": 100},
    {"day": 7, "daily_cap": 2_000, "hourly_cap": 150},
    {"day": 8, "daily_cap": 2_800, "hourly_cap": 300},
    {"day": 9, "daily_cap": 4_000, "hourly_cap": 400},
    {"day": 10, "daily_cap": 6_000, "hourly_cap": 600},
    {"day": 11, "daily_cap": 8_500, "hourly_cap": 900},
    {"day": 12, "daily_cap": 12_000, "hourly_cap": 1_200},
    {"day": 13, "daily_cap": 17_000, "hourly_cap": 1_700},
    {"day": 14, "daily_cap": 24_000, "hourly_cap": 2_400},
    {"day": 15, "daily_cap": 34_000, "hourly_cap": 3_500},
    {"day": 16, "daily_cap": 48_000, "hourly_cap": 5_000},
    {"day": 17, "daily_cap": 57_000, "hourly_cap": 6_000},
]
FAR_FUTURE_DATE = date(9999, 12, 31)
NEWSLETTER_DIR_PATTERN = re.compile(r"^(?P<stamp>\d{8})-newsletter$")
REQUIRED_TEMPLATE_FILES = ("subject.jinja2", "body.jinja2")


@dataclass(frozen=True)
class TemplateWindow:
    key: str
    start_date: date
    end_date: date
    template_dir: str

    def contains(self, target_date: date) -> bool:
        return self.start_date <= target_date <= self.end_date


@dataclass(frozen=True)
class WarmupDayPlan:
    date: date
    day_number: int
    daily_cap: int
    hourly_cap: int | None
    template_key: str
    template_dir: str


@dataclass(frozen=True)
class WarmupThresholds:
    bounce_rate: float = 0.04
    complaint_rate: float = 0.0008
    rolling_window_hours: int = 72


@dataclass
class WarmupCampaignConfig:
    run_id: str
    sender_email: str
    reply_to: str
    template_windows: list[TemplateWindow]
    start_date: date | None = None
    end_date: date | None = None
    target_daily_cap: int | None = None
    thresholds: WarmupThresholds = field(default_factory=WarmupThresholds)
    timezone: str = "UTC"
    daily_schedule_overrides: dict[date, dict[str, int | None]] = field(default_factory=dict)
    post_baseline_daily_increment: int = 500
    post_baseline_hourly_increment: int = 25
    max_daily_cap: int | None = None
    max_hourly_cap: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    template_root: str | None = None
    source_path: Path | None = None

    def __post_init__(self) -> None:
        if not self.template_windows:
            raise ValueError("At least one template window is required")
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be before or equal to end_date")
        if self.end_date is None and self.target_daily_cap is None:
            raise ValueError("target_daily_cap is required when end_date is omitted")
        if self.target_daily_cap is not None and self.target_daily_cap <= 0:
            raise ValueError("target_daily_cap must be positive")
        if self.start_date and self.end_date:
            missing_dates = [
                scheduled_date
                for scheduled_date in daterange(self.start_date, self.end_date)
                if not any(window.contains(scheduled_date) for window in self.template_windows)
            ]
            if missing_dates:
                missing_text = ", ".join(day.isoformat() for day in missing_dates[:5])
                raise ValueError(f"Template windows do not cover campaign dates: {missing_text}")

    @property
    def has_dynamic_start(self) -> bool:
        return self.start_date is None

    def resolve_template_window(self, target_date: date) -> TemplateWindow:
        for window in self.template_windows:
            if window.contains(target_date):
                return window
        raise ValueError(f"No template window configured for {target_date.isoformat()}")

    def _target_guide(self) -> list[dict[str, int | None]] | None:
        if self.target_daily_cap == DEFAULT_TARGET_DAILY_CAP:
            return RESEND_57000_WARMUP_GUIDE
        return None

    def resolve_start_date(self, anchor_date: date | None = None) -> date:
        if self.start_date is not None:
            return self.start_date
        if anchor_date is None:
            raise ValueError("start_date is not configured and no anchor date was provided")
        return anchor_date

    def resolve_end_date(self, start_date: date) -> date:
        if self.end_date is not None:
            if start_date > self.end_date:
                raise ValueError("resolved start_date must be before or equal to end_date")
            return self.end_date

        target_daily_cap = self.target_daily_cap or DEFAULT_TARGET_DAILY_CAP
        if self.max_daily_cap is not None:
            target_daily_cap = min(target_daily_cap, self.max_daily_cap)

        target_guide = self._target_guide()
        if target_guide is not None:
            for entry in target_guide:
                if int(entry["daily_cap"]) >= target_daily_cap:
                    return start_date + timedelta(days=int(entry["day"]) - 1)

        resolved_date = start_date
        previous_cap = -1
        for day_number in range(1, 3660):
            daily_cap, _hourly_cap = self._resolve_caps(day_number, resolved_date)
            if daily_cap >= target_daily_cap:
                return resolved_date
            if daily_cap == previous_cap and day_number > len(DEFAULT_NEW_DOMAIN_BASELINE):
                raise ValueError(
                    "Warm-up schedule stops increasing before reaching target_daily_cap; "
                    "adjust post_baseline_daily_increment or max_daily_cap"
                )
            previous_cap = daily_cap
            resolved_date += timedelta(days=1)
        raise ValueError("Warm-up schedule exceeded the supported planning horizon")

    def build_schedule(self, *, start_date: date | None = None) -> list[WarmupDayPlan]:
        resolved_start_date = self.resolve_start_date(start_date)
        resolved_end_date = self.resolve_end_date(resolved_start_date)
        schedule: list[WarmupDayPlan] = []

        for target_date in daterange(resolved_start_date, resolved_end_date):
            day_number = (target_date - resolved_start_date).days + 1
            daily_cap, hourly_cap = self._resolve_caps(day_number, target_date)
            window = self.resolve_template_window(target_date)
            schedule.append(
                WarmupDayPlan(
                    date=target_date,
                    day_number=day_number,
                    daily_cap=daily_cap,
                    hourly_cap=hourly_cap,
                    template_key=window.key,
                    template_dir=window.template_dir,
                )
            )
        return schedule

    def _resolve_caps(self, day_number: int, target_date: date) -> tuple[int, int | None]:
        baseline_by_day = {entry["day"]: entry for entry in DEFAULT_NEW_DOMAIN_BASELINE}
        baseline_final = DEFAULT_NEW_DOMAIN_BASELINE[-1]
        target_guide = self._target_guide()
        guide_by_day = {int(entry["day"]): entry for entry in target_guide} if target_guide is not None else {}

        if target_date in self.daily_schedule_overrides:
            override = self.daily_schedule_overrides[target_date]
            daily_cap = int(override["daily_cap"])
            hourly_cap = coerce_optional_int(override.get("hourly_cap"))
        elif day_number in guide_by_day:
            guide_entry = guide_by_day[day_number]
            daily_cap = int(guide_entry["daily_cap"])
            hourly_cap = coerce_optional_int(guide_entry.get("hourly_cap"))
        elif day_number in baseline_by_day:
            baseline = baseline_by_day[day_number]
            daily_cap = int(baseline["daily_cap"])
            hourly_cap = coerce_optional_int(baseline.get("hourly_cap"))
        else:
            extra_days = day_number - len(DEFAULT_NEW_DOMAIN_BASELINE)
            daily_cap = int(baseline_final["daily_cap"]) + (self.post_baseline_daily_increment * extra_days)
            hourly_base = coerce_optional_int(baseline_final.get("hourly_cap")) or 0
            hourly_cap = hourly_base + (self.post_baseline_hourly_increment * extra_days)

        if self.max_daily_cap is not None:
            daily_cap = min(daily_cap, self.max_daily_cap)
        if self.max_hourly_cap is not None and hourly_cap is not None:
            hourly_cap = min(hourly_cap, self.max_hourly_cap)
        return daily_cap, hourly_cap

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "sender_email": self.sender_email,
            "reply_to": self.reply_to,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "target_daily_cap": self.target_daily_cap,
            "template_root": self.template_root,
            "template_windows": [
                {
                    "key": window.key,
                    "start_date": window.start_date.isoformat(),
                    "end_date": window.end_date.isoformat(),
                    "template_dir": window.template_dir,
                }
                for window in self.template_windows
            ],
            "thresholds": {
                "bounce_rate": self.thresholds.bounce_rate,
                "complaint_rate": self.thresholds.complaint_rate,
                "rolling_window_hours": self.thresholds.rolling_window_hours,
            },
            "timezone": self.timezone,
            "post_baseline_daily_increment": self.post_baseline_daily_increment,
            "post_baseline_hourly_increment": self.post_baseline_hourly_increment,
            "max_daily_cap": self.max_daily_cap,
            "max_hourly_cap": self.max_hourly_cap,
            "daily_schedule_overrides": {
                scheduled_date.isoformat(): {
                    "daily_cap": values["daily_cap"],
                    "hourly_cap": values.get("hourly_cap"),
                }
                for scheduled_date, values in self.daily_schedule_overrides.items()
            },
            "metadata": self.metadata,
        }


def daterange(start_date: date, end_date: date) -> Iterable[date]:
    current = start_date
    while current <= end_date:
        yield current
        current += timedelta(days=1)


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def parse_optional_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    return parse_date(str(value))


def coerce_optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _resolve_template_dir(base_path: Path, template_dir: str) -> str:
    template_path = Path(template_dir)
    if not template_path.is_absolute():
        template_path = (base_path / template_path).resolve()
    return str(template_path)


def _parse_template_windows(base_path: Path, raw_windows: list[dict[str, Any]]) -> list[TemplateWindow]:
    windows = []
    for window in raw_windows:
        windows.append(
            TemplateWindow(
                key=window["key"],
                start_date=parse_date(window["start_date"]),
                end_date=parse_date(window["end_date"]),
                template_dir=_resolve_template_dir(base_path, window["template_dir"]),
            )
        )
    return windows


def _discover_dated_templates(base_path: Path, template_root: str) -> tuple[str, list[tuple[date, str, str]]]:
    resolved_root = Path(_resolve_template_dir(base_path, template_root))
    if not resolved_root.exists():
        raise ValueError(f"Template root does not exist: {resolved_root}")
    if not resolved_root.is_dir():
        raise ValueError(f"Template root is not a directory: {resolved_root}")

    discovered: list[tuple[date, str, str]] = []
    for child in sorted(resolved_root.iterdir()):
        if not child.is_dir():
            continue
        match = NEWSLETTER_DIR_PATTERN.match(child.name)
        if not match:
            continue
        if not all((child / filename).is_file() for filename in REQUIRED_TEMPLATE_FILES):
            continue
        discovered.append((datetime.strptime(match.group("stamp"), "%Y%m%d").date(), child.name, str(child.resolve())))

    if not discovered:
        raise ValueError(f"No dated newsletter templates found under {resolved_root}")
    return str(resolved_root), discovered


def _build_discovered_template_windows(base_path: Path, template_root: str) -> tuple[str, list[TemplateWindow]]:
    resolved_root, discovered = _discover_dated_templates(base_path, template_root)
    windows: list[TemplateWindow] = []
    for index, (template_date, template_key, template_dir) in enumerate(discovered):
        next_start = discovered[index + 1][0] if index + 1 < len(discovered) else None
        window_end = (next_start - timedelta(days=1)) if next_start is not None else FAR_FUTURE_DATE
        windows.append(
            TemplateWindow(
                key=template_key,
                start_date=template_date,
                end_date=window_end,
                template_dir=template_dir,
            )
        )
    return resolved_root, windows


def _load_template_configuration(base_path: Path, payload: dict[str, Any]) -> tuple[str | None, list[TemplateWindow]]:
    raw_windows = payload.get("template_windows") or []
    if raw_windows:
        return None, _parse_template_windows(base_path, raw_windows)

    template_root = payload.get("template_root")
    if template_root:
        return _build_discovered_template_windows(base_path, template_root)

    raise ValueError("Warm-up config must define either template_windows or template_root")


def load_campaign_config(config_path: str | Path) -> WarmupCampaignConfig:
    config_file = Path(config_path).resolve()
    payload = json.loads(config_file.read_text())
    base_path = config_file.parent

    thresholds_payload = payload.get("thresholds", {})
    overrides_payload = payload.get("daily_schedule_overrides", {})
    start_date = parse_optional_date(payload.get("start_date"))
    end_date = parse_optional_date(payload.get("end_date"))
    target_daily_cap = coerce_optional_int(payload.get("target_daily_cap"))
    if end_date is None and target_daily_cap is None:
        target_daily_cap = DEFAULT_TARGET_DAILY_CAP
    template_root, template_windows = _load_template_configuration(base_path, payload)

    config = WarmupCampaignConfig(
        run_id=payload["run_id"],
        sender_email=payload.get("sender_email", "no-reply@news.acme.example"),
        reply_to=payload.get("reply_to", "hello@acme.example"),
        start_date=start_date,
        end_date=end_date,
        target_daily_cap=target_daily_cap,
        template_windows=template_windows,
        thresholds=WarmupThresholds(
            bounce_rate=float(thresholds_payload.get("bounce_rate", 0.04)),
            complaint_rate=float(thresholds_payload.get("complaint_rate", 0.0008)),
            rolling_window_hours=int(thresholds_payload.get("rolling_window_hours", 72)),
        ),
        timezone=payload.get("timezone", "UTC"),
        post_baseline_daily_increment=int(payload.get("post_baseline_daily_increment", 500)),
        post_baseline_hourly_increment=int(payload.get("post_baseline_hourly_increment", 25)),
        max_daily_cap=coerce_optional_int(payload.get("max_daily_cap")),
        max_hourly_cap=coerce_optional_int(payload.get("max_hourly_cap")),
        daily_schedule_overrides={
            parse_date(day): {
                "daily_cap": int(values["daily_cap"]),
                "hourly_cap": coerce_optional_int(values.get("hourly_cap")),
            }
            for day, values in overrides_payload.items()
        },
        metadata=payload.get("metadata", {}),
        template_root=template_root,
        source_path=config_file,
    )
    return config
