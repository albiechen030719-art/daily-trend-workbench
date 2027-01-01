"""Log-weighted midrank normalization gives ties identical scores, even without metrics."""
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime

from app.common import count

WEIGHTS = {
    "x": {"likes":1,"reposts":3,"replies":2,"bookmarks":2,"views":0.003},
    "reddit":{"score":1,"comments":2,"awards":3},
    "youtube":{"views":0.01,"likes":1,"comments":3},
    "hackernews":{"points":1,"comments":1.8},
    "github":{"stars_today":5,"stars":0.008,"forks":0.05},
    "rss":{"points":1,"comments":2,"likes":1},
}


def raw_score(platform: str, metrics: dict) -> float:
    return round(sum(weight * count(metrics.get(key)) for key,weight in WEIGHTS[platform].items()),4)


def normalize(rows: list) -> dict[int,float]:
    """Separate distributions per platform. Avoid rewarding ties by list order."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["platform"]].append(math.log1p(r["score_raw"]))
    for scores in groups.values():
        scores.sort()
    result = {}
    for r in rows:
        scores = groups[r["platform"]]
        value = math.log1p(r["score_raw"])
        midrank = (bisect_left(scores,value)+bisect_right(scores,value))/(2*len(scores))
        strength = value/scores[-1] if scores[-1] else .5
        result[r["id"]] = round(100*(.75*midrank+.25*strength),3)
    return result


def final_score(normalized: float, published: datetime, now: datetime, platform_count: int=1) -> float:
    age_hours = max(0,(now-published).total_seconds()/3600)
    boost = 22 if platform_count >= 3 else 12 if platform_count == 2 else 0
    return round(min(100,max(0,normalized * 2**(-age_hours/36)+boost)),3)
