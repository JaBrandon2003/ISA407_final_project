"""时间工具：判断活动 / 通知是否已过时。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from .common import err, ok

WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


class CurrentTimeArgs(BaseModel):
    timezone: str = Field(
        default="Asia/Shanghai",
        description="IANA 时区名，如 Asia/Shanghai（默认）、UTC、America/New_York",
    )


@tool("get_current_time", args_schema=CurrentTimeArgs)
def get_current_time(timezone: str = "Asia/Shanghai") -> str:
    """查询当前真实时间（不要凭记忆猜测今天的日期）。

    什么时候用：
    - 用户问"现在几点 / 今天几号 / 今天星期几"；
    - 需要判断某条通知、活动、报名截止时间是否已经过时；
    - 需要计算"距今还有几天"（用本工具返回的 unix 秒减去文章的 publish_time）。
    什么时候不要用：不需要时间基准的纯知识性问题。
    返回：{ok, data: {timezone, now, date, time, weekday, unix, utc_offset}, error, meta}
    """
    try:
        tz = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return err(
            f"未知时区: {timezone}",
            hint="请使用 IANA 时区名，例如 Asia/Shanghai、UTC",
        )

    now = datetime.now(tz)
    return ok(
        {
            "timezone": timezone,
            "now": now.isoformat(timespec="seconds"),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "weekday": WEEKDAYS[now.weekday()],
            "unix": int(now.timestamp()),
            "utc_offset": now.strftime("%z"),
        },
        usage="把文章 publish_time（Unix 秒）与本工具的 unix 比较，小于当前时间即为已发布/已开始，结合正文中的截止日期判断是否过时",
    )
