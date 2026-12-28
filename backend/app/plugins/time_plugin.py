import re
from datetime import UTC, datetime, timedelta
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field

from app.plugins.base import BasePlugin, PluginError, PluginResult

TZ_PATTERN = re.compile(r"^[A-Za-z0-9_/+:-]{1,64}$")

FIXED_TZ_FALLBACKS: dict[str, dt_timezone] = {
    "UTC": UTC,
    "Asia/Dhaka": dt_timezone(timedelta(hours=6)),
    "Asia/Kolkata": dt_timezone(timedelta(hours=5, minutes=30)),
    "Asia/Karachi": dt_timezone(timedelta(hours=5)),
    "Asia/Dubai": dt_timezone(timedelta(hours=4)),
    "Asia/Kathmandu": dt_timezone(timedelta(hours=5, minutes=45)),
    "Asia/Bangkok": dt_timezone(timedelta(hours=7)),
    "Asia/Singapore": dt_timezone(timedelta(hours=8)),
    "Asia/Tokyo": dt_timezone(timedelta(hours=9)),
}


class TimeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str = Field(default="Asia/Dhaka", min_length=1, max_length=64)


class TimePlugin(BasePlugin):
    name = "time"
    description = "Get the current date and time for a validated timezone."
    input_model = TimeInput

    async def run(self, params: BaseModel) -> PluginResult:
        assert isinstance(params, TimeInput)
        tz_name = params.timezone.strip()
        if not TZ_PATTERN.match(tz_name):
            raise PluginError("Invalid timezone format.", status_code=400)

        try:
            tz_info = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError as exc:
            fallback = FIXED_TZ_FALLBACKS.get(tz_name)
            if fallback is None:
                raise PluginError(
                    "Unknown or unavailable timezone. On Windows, install tzdata for full IANA zones.",
                    status_code=400,
                ) from exc
            tz_info = fallback

        now = datetime.now(tz_info)
        offset = now.strftime("%z")
        formatted_offset = f"{offset[:3]}:{offset[3:]}" if len(offset) == 5 else "+00:00"
        return PluginResult(
            summary=f"{now.strftime('%A, %Y-%m-%d %I:%M %p')} ({tz_name})",
            data={
                "timezone": tz_name,
                "iso": now.isoformat(),
                "date": now.strftime("%Y-%m-%d"),
                "time_24h": now.strftime("%H:%M:%S"),
                "time_12h": now.strftime("%I:%M %p"),
                "weekday": now.strftime("%A"),
                "utc_offset": formatted_offset,
            },
        )
