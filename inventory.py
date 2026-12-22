"""Inventory and end-of-list logic, independent of Windows."""

import csv
import os
import re
import unicodedata
from pathlib import Path


def csv_value(value):
    # Keep original strings in JSON, protect text columns when opened in Excel.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def key(name):
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def counts(text):
    # The game displays normal / glossy / royal ownership.
    text = text.strip().replace("／", "/").replace("|", "/")
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*", text)
    if not m:
        m = re.fullmatch(r"\s*(\d+)\s+(\d+)\s+(\d+)\s*", text)
    return tuple(map(int, m.groups())) if m else None


def valid_name(name):
    s = key(name)
    return bool(s) and (any(c.isalnum() for c in s)) and sum(c.isalnum() for c in s) >= 1


def exact_three(observations, bottom):
    # Exact normalized title and all three displayed quantities, same physical tile.
    return bool(
        bottom
        and len(observations) >= 3
        and valid_name(observations[-1][0])
        and all(
            (key(n), tuple(q), slot)
            == (key(observations[-1][0]), tuple(observations[-1][1]), observations[-1][2])
            for n, q, slot in observations[-3:]
        )
    )


class Inventory:
    def __init__(self):
        self.cards = {}
        self.slots = {}
        self.conflicts = []

    def add(self, name, quantities, slot, fingerprint):
        n = key(name)
        q = tuple(quantities)
        if not valid_name(name) or len(q) != 3 or min(q) < 0 or sum(q) == 0:
            raise ValueError("Invalid name or ownership")
        if slot in self.slots:
            old_name, old_q = self.slots[slot]
            if (n, q) != (old_name, old_q):
                self.conflicts.append((slot, old_name, n, old_q, q))
            return False
        self.slots[slot] = (n, q)
        entry = self.cards.setdefault(n, {"name": name, "variants": []})
        # Same visible artwork and quantity from a different slot is ambiguous.
        # Do not silently add a second copy of a possibly identical entry.
        for variant in entry["variants"]:
            if (variant["fingerprint"] ^ fingerprint).bit_count() <= 4 and variant["q"] == q:
                variant["slots"].append(slot)
                return False
        entry["variants"].append({"q": q, "fingerprint": fingerprint, "slots": [slot]})
        return True

    def export(self, directory, include_collection=True):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        inventory = []
        variants = []
        for entry in sorted(self.cards.values(), key=lambda e: key(e["name"])):
            vs = entry["variants"]
            totals = [sum(v["q"][i] for v in vs) for i in range(3)]
            ambiguous = len(vs) > 1 or any(len(v["slots"]) > 1 for v in vs)
            inventory.append(
                [
                    entry["name"],
                    sum(totals),
                    *totals,
                    len(vs),
                    max(sum(v["q"]) for v in vs),
                    "YES" if ambiguous else "NO",
                ]
            )
            for v in vs:
                variants.append(
                    [
                        entry["name"],
                        *v["q"],
                        sum(v["q"]),
                        format(v["fingerprint"], "016x"),
                        str(v["slots"]),
                    ]
                )
        for filename, headers, rows in [
            (
                "collection.csv",
                [
                    "card_name",
                    "estimated_total",
                    "normal",
                    "glossy",
                    "royal",
                    "variants",
                    "observed_max",
                    "review_variants",
                ],
                inventory,
            ),
            (
                "variants.csv",
                ["card_name", "normal", "glossy", "royal", "total", "art_hash", "slots"],
                variants,
            ),
            (
                "conflicts.csv",
                ["slot", "old_name", "new_name", "old_counts", "new_counts"],
                self.conflicts,
            ),
        ]:
            if not include_collection and filename == "collection.csv":
                continue
            target = directory / filename
            tmp = target.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                writer.writerows([csv_value(v) for v in row] for row in rows)
            os.replace(tmp, target)
