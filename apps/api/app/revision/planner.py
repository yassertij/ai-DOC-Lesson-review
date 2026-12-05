"""Deterministic revision planner (spec §4.8). No model call, no randomness: same input, same plan.

Hard rule: the minutes scheduled on a day (including manually edited sessions) never exceed the
daily budget, and nothing is scheduled outside the allowed weekdays or on/after the exam day."""
import math
from dataclasses import dataclass, field
from datetime import date, timedelta

LEVEL = {"very_simple": 0.8, "intermediate": 1.0, "university": 1.15, "advanced": 1.3}  # course levels
CARD_MINUTES = 0.5  # 30 s per due card
MIN_PIECE = 5  # never schedule a study fragment shorter than this


@dataclass
class Item:
    id: str
    title: str
    level: str = "intermediate"
    mastery: float = 0.0
    prereqs: list[str] = field(default_factory=list)


@dataclass
class Session:
    day: date
    lesson_id: str | None
    activity: str  # study | exercises | review | flashcards
    minutes: int


@dataclass
class Plan:
    sessions: list[Session]
    deficit_minutes: int
    uncovered: list[str]  # lesson ids not (fully) covered
    daily_minutes_needed: int


def tasks_for(it: Item) -> list[tuple[str, int]]:
    if it.mastery >= 0.8:
        return [("review", 10)]
    study = max(10, round(30 * LEVEL.get(it.level, 1.0) * (1 - it.mastery)))
    return [("study", study), ("exercises", 15)]


def order(items: list[Item], priority: list[str]) -> list[Item]:
    """Topological order on prerequisites; ties broken by priority, then course order. Cycles
    are cut by falling back to course order."""
    pos = {it.id: i for i, it in enumerate(items)}
    rank = {lid: i for i, lid in enumerate(priority)}
    key = lambda it: (rank.get(it.id, len(rank)), pos[it.id])  # noqa: E731
    pending = {it.id: {p for p in it.prereqs if p in pos and p != it.id} for it in items}
    by_id = {it.id: it for it in items}
    out: list[Item] = []
    while pending:
        ready = [by_id[i] for i, deps in pending.items() if not deps] or [by_id[min(pending, key=pos.get)]]
        nxt = min(ready, key=key)
        out.append(nxt)
        del pending[nxt.id]
        for deps in pending.values():
            deps.discard(nxt.id)
    return out


def build(today: date, exam: date, daily: int, weekdays: set[int], items: list[Item],
          priority: list[str] | None = None, card_due: list[date] | None = None,
          fixed: dict[date, int] | None = None) -> Plan:
    days = [today + timedelta(n) for n in range(max(0, (exam - today).days))]
    days = [d for d in days if d.weekday() in weekdays]
    fixed = fixed or {}
    cap = {d: max(0, daily - fixed.get(d, 0)) for d in days}
    sessions: list[Session] = []

    # Flashcards first: due cards are reviewed on their due day, or carried to the next day.
    cards = sorted(card_due or [])
    carried = 0
    for d in days:
        while cards and cards[0] <= d:
            cards.pop(0)
            carried += 1
        m = min(math.ceil(carried * CARD_MINUTES), cap[d] // 4)
        if m:
            sessions.append(Session(d, None, "flashcards", m))
            cap[d] -= m
            carried = max(0, carried - int(m / CARD_MINUTES))

    work = [(it.id, act, mins) for it in order(items, priority or []) for act, mins in tasks_for(it)]
    demand = sum(w[2] for w in work)
    left: dict[str, int] = {}
    i, di = 0, 0
    while i < len(work) and di < len(days):
        lid, act, need = work[i]
        d = days[di]
        need = left.get(f"{i}", need)
        if cap[d] < min(MIN_PIECE, need):
            di += 1
            continue
        take = min(need, cap[d])
        sessions.append(Session(d, lid, act, take))
        cap[d] -= take
        if take == need:
            i += 1
        else:
            left[f"{i}"] = need - take
    remaining = left.get(f"{i}", work[i][2]) + sum(w[2] for w in work[i + 1:]) if i < len(work) else 0
    uncovered = list(dict.fromkeys(w[0] for w in work[i:]))

    if not remaining and days and cap[days[-1]] >= MIN_PIECE:  # final general review
        sessions.append(Session(days[-1], None, "review", cap[days[-1]]))
        cap[days[-1]] = 0
    sessions.sort(key=lambda s: s.day)  # stable: keeps order within a day
    need_daily = daily + (math.ceil(remaining / len(days)) if days and remaining else 0)
    if not days and demand:
        need_daily = 0  # no study day at all: only the scope or the dates can change
    return Plan(sessions, remaining, uncovered, need_daily)
