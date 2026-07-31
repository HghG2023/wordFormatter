CHINESE_DIGITS = "零一二三四五六七八九"


def to_chinese_number(value: int) -> str:
    if value <= 0:
        return str(value)
    if value < 10:
        return CHINESE_DIGITS[value]
    if value == 10:
        return "十"
    if value < 20:
        return "十" + CHINESE_DIGITS[value - 10]
    if value < 100:
        tens, ones = divmod(value, 10)
        return CHINESE_DIGITS[tens] + "十" + (CHINESE_DIGITS[ones] if ones else "")
    return str(value)

