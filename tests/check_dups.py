import sys
from collections import Counter

import ijson


def main(path):
    counts = Counter()
    with open(path, "rb") as f:
        for item in ijson.items(f, "item"):
            if "ration_card_details" not in item and "table" in item:
                continue
            details = item.get("ration_card_details")
            key = details.get("राशनकार्ड संख्या") if isinstance(details, dict) else None
            if not isinstance(key, str) or not key.strip():
                raise ValueError("Missing card number")
            counts[key] += 1

    print(f"Unique cards: {len(counts)}")
    print(f"Repeated cards: {sum(n > 1 for n in counts.values())}")
    print(f"Card records: {sum(counts.values())}")


if __name__ == "__main__":
    main(sys.argv[1])
