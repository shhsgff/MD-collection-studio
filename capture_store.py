"""Append every new slot first. Only the observed title determines its library."""

import csv
import json
import os
from pathlib import Path

from inventory import Inventory, key, csv_value

FINISHES = ["normal", "glossy", "royal"]
FIELDS = [
    "row",
    "column",
    "name",
    *FINISHES,
    "status",
    "card_image",
    "detail_image",
    "attribute_image",
    "detail_text",
    "count_source",
    "dustable",
    "title_samples",
]
SUMMARY = [
    "card_name",
    "estimated_total",
    *FINISHES,
    "variants",
    "observed_max",
    "review_variants",
    "observations",
    "total",
    "review",
    "dustable",
]


def atomic_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def write_csv(path, fields, rows):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        for row in rows:
            writer.writerow(csv_value(row[field]) for field in fields)
    os.replace(tmp, path)


class CaptureStore:
    def __init__(self, out):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "cards").mkdir(exist_ok=True)
        self.rows, self.slots, self.library = [], set(), {}
        self.inv = Inventory()
        self.review = 0
        self.duplicates = 0
        write_csv(self.out / "scans.csv", FIELDS, [])
        self.summary()

    def add(
        self,
        slot,
        name,
        q,
        tile,
        detail,
        attribute,
        text,
        status,
        *,
        art=0,
        source="triple",
        dust=None,
        samples=(),
    ):
        if slot in self.slots:
            return
        row, col = slot
        stem = f"{row + 1:05d}-{col + 1:02d}"
        paths = [f"cards/{stem}-{part}.png" for part in ("tile", "detail", "attribute")]
        for image, path in zip((tile, detail, attribute), paths):
            image.save(self.out / path)
        frames = []
        for idx, sample in enumerate(samples):
            filename = f"cards/{stem}-title-{idx + 1}.png"
            sample.save(self.out / filename)
            frames.append(filename)
        record = dict(
            zip(
                FIELDS,
                [
                    row + 1,
                    col + 1,
                    name or "",
                    *(q or ("",) * 3),
                    status,
                    *paths,
                    text,
                    source,
                    dust if dust is not None else "",
                    " | ".join(frames),
                ],
            )
        )
        with (self.out / "scans.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.rows.append(record)
        self.slots.add(slot)
        self.review += int(status != "OK")
        if name:
            index = key(name)
            entry = self.library.setdefault(index, {"library_name": name, "observations": []})
            if len(entry["observations"]) == 1:
                self.duplicates += 1
            entry["observations"].append(record)
            if q:
                self.inv.add(name, q, slot, art)
        with (self.out / "scans.csv").open("a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(csv_value(record[field]) for field in FIELDS)
        # Only append the raw log per click. Do not rebuild a growing library
        # thousands of times on the UI path.
        if len(self.rows) == 1 or len(self.rows) % 60 == 0:
            self.summary()
        return record

    def aggregate(self):
        for index, entry in self.library.items():
            rows = entry["observations"]
            valid = {tuple(r[k] for k in FINISHES) for r in rows if r["normal"] != ""}
            max_count = max(map(sum, valid), default="")
            review = len(rows) > 1 or any(r["status"] != "OK" for r in rows)
            # Conflicting or missing quantities are not zero. A second reading
            # of the same displayed total is not a second set of owned cards.
            if len(valid) == 1 and all(
                r["normal"] != "" and r["count_source"] == "triple" for r in rows
            ):
                q = next(iter(valid))
                total = sum(q)
            else:
                q, total = ("",) * 3, ""
            variants = len(self.inv.cards.get(index, {}).get("variants", []))
            flag = "YES" if review else "NO"
            dust = max((r["dustable"] for r in rows if r["dustable"] != ""), default="")
            yield dict(
                zip(
                    SUMMARY,
                    [
                        entry["library_name"],
                        total,
                        *q,
                        variants,
                        max_count,
                        flag,
                        len(rows),
                        total,
                        flag,
                        dust,
                    ],
                )
            )

    def summary(self):
        db = {v["library_name"]: v for v in self.library.values()}
        atomic_json(self.out / "library.json", db)
        write_csv(self.out / "collection.csv", SUMMARY, self.aggregate())
        self.inv.export(self.out, include_collection=False)
        return len(self.library)
