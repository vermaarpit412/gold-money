"""Read-only matching of payment events, independent of file order."""
import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

FIELDS = ("event_id", "user", "order_id", "charge_id", "type", "inr")


def analyze(raw):
    raw = raw.lstrip("\ufeff").strip()
    if raw.startswith("["):
        records = json.loads(raw)
    else:
        reader = csv.DictReader(io.StringIO(raw), strict=True)
        if sorted(reader.fieldnames or []) != sorted(FIELDS):
            raise ValueError("Expected CSV header " + ",".join(FIELDS) + " or a JSON array.")
        records = list(reader)
    if not 1 <= len(records) <= 10000:
        raise ValueError("Supply 1 to 10000 event rows.")
    issues = []
    seen, facts, owners = {}, {}, {}
    orders = defaultdict(dict)
    confirmations = {}

    def flag(kind, rows, **details):
        issues.append(dict(kind=kind, rows=rows, **details))

    for row, item in enumerate(records, 1):
        if not isinstance(item, dict) or set(item) != set(FIELDS) or any(
            not isinstance(v, str) or not 0 < len(v.strip()) <= 100 for v in item.values()
        ):
            flag("invalid_row", [row], reason="Expected six nonempty string fields.")
            continue
        event, user, order, charge, kind, value = (item[f].strip() for f in FIELDS)
        kind = kind.lower()
        if kind not in ("charge", "confirm") or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", value):
            flag("invalid_row", [row], reason="Use charge or confirm and a plain INR decimal.")
            continue
        whole, _, cents = value.partition(".")
        value = str(int(whole)) + "." + cents.ljust(2, "0")
        if value == "0.00":
            flag("invalid_row", [row], reason="Amount must be positive.")
            continue
        identity = (user, order, charge)
        details = dict(user=user, order_id=order, charge_id=charge, inr=value)
        fact = (*identity, kind, value)
        if event in seen and seen[event][0] != fact:
            flag("conflicting_event_id", [seen[event][1], row], event_id=event, **details)
        seen.setdefault(event, (fact, row))
        if fact in facts:
            flag("duplicate", [facts[fact], row], event_id=event, **details)
            continue
        facts[fact] = row
        if charge in owners and owners[charge][0] != identity:
            flag("reused_charge_id", [owners[charge][1], row], **details)
        owners.setdefault(charge, (identity, row))
        group = orders[user, order] if kind == "charge" else confirmations
        if identity in group:
            flag("conflicting_amount", [group[identity][0], row], **details)
        else:
            group[identity] = (row, value)

    for (user, order), charges in orders.items():
        if len(charges) > 1:
            flag("double_charge", [v[0] for v in charges.values()], user=user, order_id=order,
                 charges=[dict(charge_id=k[2], inr=v[1]) for k, v in charges.items()])
        for key, (row, value) in charges.items():
            details = dict(user=user, order_id=order, charge_id=key[2], inr=value)
            if key not in confirmations:
                flag("missing_confirmation", [row], **details)
            elif confirmations[key][1] != value:
                other, confirmed = confirmations[key]
                flag("amount_mismatch", [row, other], confirmed_inr=confirmed, **details)
    for (user, order, charge), (row, value) in confirmations.items():
        if (user, order, charge) not in orders.get((user, order), {}):
            flag("orphan_confirmation", [row], user=user, order_id=order, charge_id=charge, inr=value)
    return dict(rows=len(records), unique_charges=sum(map(len, orders.values())),
                counts=dict(Counter(i["kind"] for i in issues)), anomalies=issues)


if __name__ == "__main__":
    try:
        print(json.dumps(analyze(Path(sys.argv[1]).read_text(encoding="utf-8-sig")), indent=2))
    except (ValueError, OSError, IndexError, csv.Error) as error:
        sys.exit(f"Use python reconcile.py sample.csv. {error}")
