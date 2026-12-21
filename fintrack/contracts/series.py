"""
contracts/series.py - Regelmäßige Abbuchungen in Kontoumsätzen finden, ohne Datenbank.

Aus den Abbuchungen eines Empfängers entstehen Reihen: Kommt er im festen Abstand, ist es eine
Reihe, bei Fixkosten auch mit schwankendem Betrag (Strom). Sonst wird nach Betrag getrennt, denn
hinter "Google" können mehrere Abos stecken. Reihen, die zeitlich aneinander anschließen und ein
markantes Wort teilen, sind derselbe Vertrag unter neuem Namen. Gleiche Abbuchungen am selben Tag
(zwei Policen zu je 36 €) zählen als eine mit der Summe.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from statistics import median

# Zahlweise, Abstand in Tagen (von, bis), wie oft mindestens, nach wie vielen Tagen Stille beendet
INTERVALS = [
    ('monthly', 25, 35, 3, 45),
    ('quarterly', 80, 100, 2, 120),
    ('half_yearly', 170, 195, 2, 215),
    ('yearly', 350, 380, 2, 410),
]
SILENCE = {name: silence for name, _, _, _, silence in INTERVALS}
# Beträge einer Reihe dürfen um so viel springen (z.B. Preiserhöhung)
AMOUNT_SPREAD = 0.15
# Dieser Anteil der Abstände muss passen; ein ausgefallener Monat macht noch keinen anderen Vertrag
REGULAR_SHARE = 0.7
# Außerhalb der Fixkosten sind zwei ähnliche Beträge oft Zufall (zwei Einkäufe im Abstand eines Quartals)
MIN_VARIABLE = 3


@dataclass
class Charge:
    """Eine Abbuchung; key ist der Empfänger, fixed ob sie zu den Fixkosten zählt."""
    day: object
    amount: float
    key: str
    fixed: bool
    words: frozenset
    booking: object = None


@dataclass
class Series:
    charges: list
    interval: str
    # Der Empfänger bucht mehrere Reihen ab: dann unterscheidet sie nur der Betrag
    split: bool = False
    amount: float = 0.0
    keys: list = field(default_factory=list)

    @property
    def last_day(self):
        return self.charges[-1].day

    def ended(self, today):
        return (today - self.last_day).days > SILENCE[self.interval]


def close(a, b):
    return abs(a - b) <= max(a, b) * AMOUNT_SPREAD


def interval_of(days):
    """Zahlweise zu sortierten, verschiedenen Tagen, sonst None."""
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    if not gaps:
        return None
    middle = median(gaps)
    for name, low, high, minimum, _ in INTERVALS:
        if low <= middle <= high and len(days) >= minimum:
            fitting = sum(low - 4 <= gap <= high + 4 for gap in gaps)
            return name if fitting >= len(gaps) * REGULAR_SHARE else None
    return None


def _per_day(charges):
    """[(Tag, Summe)] - gleiche Abbuchungen am selben Tag zusammen."""
    totals = defaultdict(float)
    for charge in charges:
        totals[charge.day] += charge.amount
    return sorted(totals.items())


def _steady(charges):
    amounts = [amount for _, amount in _per_day(charges)]
    return all(close(a, b) for a, b in zip(amounts, amounts[1:]))


def _coincidence(days):
    """Zu wenige Abbuchungen für ein Abo; zwei zählen nur bei genau gleichem Betrag (Jahresabo)."""
    return len(days) < MIN_VARIABLE and len({round(amount, 2) for _, amount in days}) > 1


def _interval(charges, any_amount):
    """Zahlweise einer Reihe; any_amount erlaubt schwankende Beträge."""
    if not any_amount and not _steady(charges):
        return None
    days = _per_day(charges)
    if not all(c.fixed for c in charges) and _coincidence(days):
        return None
    return interval_of([day for day, _ in days])


def _by_amount(charges):
    """Trennt nach Betrag: jede Abbuchung kommt zur Reihe mit dem ähnlichsten letzten Betrag."""
    groups = []
    for charge in charges:
        fitting = [g for g in groups if close(g[-1].amount, charge.amount)]
        if fitting:
            min(fitting, key=lambda g: abs(g[-1].amount - charge.amount)).append(charge)
        else:
            groups.append([charge])
    return groups


def _follows(first, second):
    """Fängt second an, wo first aufhört? Dann hat wohl nur der Empfänger seinen Namen geändert."""
    if not timedelta(days=14) <= second[0].day - first[-1].day <= timedelta(days=100):
        return False
    return close(first[-1].amount, second[0].amount) and bool(first[-1].words & second[0].words)


def _merge(groups):
    """Hängt Reihen verschiedener Empfänger aneinander, wenn zusammen eine regelmäßige daraus wird."""
    merged = []
    for group in sorted(groups, key=lambda g: (g[0].day, g[-1].day)):
        for index, earlier in enumerate(merged):
            if earlier[-1].key != group[0].key and _follows(earlier, group) and _interval(earlier + group, False):
                merged[index] = earlier + group
                break
        else:
            merged.append(group)
    return merged


def find_series(charges):
    """Alle regelmäßigen Reihen in den Abbuchungen eines Kontos."""
    by_key = defaultdict(list)
    for charge in sorted(charges, key=lambda c: (c.day, c.amount)):
        by_key[charge.key].append(charge)

    groups, split = [], set()
    for key, own in by_key.items():
        if _interval(own, any_amount=all(c.fixed for c in own)):
            groups.append(own)
            continue
        parts = _by_amount(own)
        if sum(1 for part in parts if _interval(part, False)) > 1:
            split.add(key)
        groups.extend(parts)

    result = []
    for group in _merge(groups):
        interval = _interval(group, any_amount=all(c.fixed for c in group))
        if not interval:
            continue
        keys = list(dict.fromkeys(c.key for c in reversed(group)))
        result.append(Series(group, interval, split=len(keys) == 1 and keys[0] in split,
                             amount=round(_per_day(group)[-1][1], 2), keys=keys))
    return result
