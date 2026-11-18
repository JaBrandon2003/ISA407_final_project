"""极简 Prometheus 指标：进程内计数器，避免为此引入额外依赖。

只暴露 counter / 累计耗时，足够覆盖 README 1.3 的 `/metrics` 约定。
"""

from __future__ import annotations

import threading
from collections import defaultdict

_lock = threading.Lock()
_values: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
_names: set[str] = set()


def inc(name: str, value: float = 1.0, **labels: str) -> None:
    key = (name, tuple(sorted((k, str(v)) for k, v in labels.items())))
    with _lock:
        _names.add(name)
        _values[key] += value


def observe(name: str, ms: float, **labels: str) -> None:
    """记录一次耗时：同时累加 `_sum` 与 `_count`。"""
    inc(f"{name}_sum", ms, **labels)
    inc(f"{name}_count", 1, **labels)


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.3f}"


def render() -> str:
    with _lock:
        snapshot = dict(_values)
        names = set(_names)

    grouped: dict[str, list[str]] = defaultdict(list)
    for (name, labels), value in snapshot.items():
        base = name
        for suffix in ("_sum", "_count"):
            if name.endswith(suffix) and name[: -len(suffix)] in names:
                base = name[: -len(suffix)]
                break
        label_str = (
            "{" + ",".join(f'{k}="{v}"' for k, v in labels) + "}" if labels else ""
        )
        grouped[base].append(f"{name}{label_str} {_fmt(value)}")

    lines: list[str] = []
    for base in sorted(grouped):
        lines.append(f"# TYPE {base} counter")
        lines.extend(sorted(grouped[base]))
    return "\n".join(lines) + "\n"
