import re
from datetime import datetime


def validate_month(month_str: str) -> bool:
    if not isinstance(month_str, str):
        return False
    if not re.match(r'^\d{4}/\d{2}$', month_str):
        return False
    try:
        datetime.strptime(month_str, "%Y/%m")
        return True
    except ValueError:
        return False


def validate_date_range(start: str, end: str):
    if not validate_month(start):
        return False, "起始月份格式错误，请使用 YYYY/MM"
    if not validate_month(end):
        return False, "截止月份格式错误，请使用 YYYY/MM"
    try:
        start_dt = datetime.strptime(start, "%Y/%m")
        end_dt = datetime.strptime(end, "%Y/%m")
        if start_dt > end_dt:
            return False, "起始月份不能晚于截止月份"
        return True, ""
    except ValueError:
        return False, "日期解析错误"
