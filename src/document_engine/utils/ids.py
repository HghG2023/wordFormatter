from collections import defaultdict

_COUNTERS = defaultdict(int)


def new_id(prefix: str) -> str:
    _COUNTERS[prefix] += 1
    return f"{prefix}_{_COUNTERS[prefix]:06d}"


def reset_ids() -> None:
    _COUNTERS.clear()

