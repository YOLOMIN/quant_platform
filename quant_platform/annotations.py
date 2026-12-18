from dataclasses import dataclass


@dataclass(frozen=True)
class Marker:
    index: int
    side: int
    label: str


def breakout_markers(bars):
    markers = []
    for i in range(20, len(bars)):
        prior = bars[i-20:i]
        if bars[i].close > max(b.high for b in prior):
            markers.append(Marker(i, 1, '多条件 / 空退出'))
        elif bars[i].close < min(b.low for b in prior):
            markers.append(Marker(i, -1, '空条件 / 多退出'))
    return markers
