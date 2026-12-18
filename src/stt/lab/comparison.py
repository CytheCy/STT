"""Compare aligned reference positions, retaining separate insertion slots."""


def alignments(records, stage):
    columns = []
    slots = {}
    for r in records:
        if r["reference"] != records[0]["reference"] or r["sha256"] != records[0]["sha256"]:
            raise ValueError("Comparison requires identical reference and audio")
        cursor = gap = 0
        cells = {}
        for kind, gold, found in r["scores"].get(stage, {}).get("alignment", []):
            if gold:
                pos = (cursor, 1, 0)
                cursor += 1
                gap = 0
            else:
                pos = (cursor, 0, gap)
                gap += 1
            slots[pos] = gold
            cells[pos] = (kind, found)
        columns.append(cells)
    for pos, gold in sorted(slots.items()):
        row = [c.get(pos, ("correct", "")) for c in columns]
        errors = [k != "correct" for k, _ in row]
        if all(errors):
            label = "Shared error site"
        elif errors[0]:
            label = "Corrected by alternative"
        elif any(errors):
            label = "New error"
        else:
            label = "correct"
        yield [label, gold, *[s if k == "correct" else f"{s or '—'} ({k})" for k, s in row]]


def measurements(record, stage):
    env = record["environment"]
    score = record["scores"].get(stage, {})
    wall = record["recognition_seconds"]
    events = record["segments"]
    peak = max((e.get("peak_mib", 0) for e in events), default=0)
    seconds = sum(e.get("inference", 0) for e in events)
    cpu = sum(e.get("cpu", 0) for e in events)
    return [
        env["model"],
        env["precision"],
        score.get("wer"),
        score.get("cer"),
        score.get("punctuation", {}).get("f1"),
        score.get("capitalization"),
        score.get("preferred", {}).get("accuracy"),
        wall,
        wall * 16000 / record["frames"],
        peak or None,
        cpu / seconds if seconds else None,
    ]
