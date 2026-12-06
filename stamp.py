#!/usr/bin/env python3
"""Date de première apparition de chaque article (« firstSeen »).

  python3 stamp.py <out> <prev_firstseen.json>

Lit <out>/feeds.json et le firstseen.json du passage précédent (branche data),
ajoute « firstSeen » à chaque article et écrit <out>/firstseen.json.
Un article déjà vu garde sa date ; une entrée est oubliée 4 jours après sa première apparition.
La routine Claude ne traite que les articles apparus après son dernier passage (son « curseur »).
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

out = Path(sys.argv[1])
try:
    prev = json.loads(Path(sys.argv[2]).read_text())
except (OSError, ValueError):
    prev = {}
feeds = json.loads((out / "feeds.json").read_text())
now = feeds["generatedAt"]
keep_after = (datetime.fromisoformat(now) - timedelta(days=4)).isoformat(timespec="seconds")

stamps = {k: v for k, v in prev.items() if isinstance(v, str) and v >= keep_after}
new = 0
for lst in feeds["regions"].values():
    for it in lst:
        if it["id"] not in stamps:
            stamps[it["id"]] = now
            new += 1
        it["firstSeen"] = stamps[it["id"]]

(out / "feeds.json").write_text(json.dumps(feeds, ensure_ascii=False, indent=1))
(out / "firstseen.json").write_text(json.dumps(stamps, separators=(",", ":")))
print(f"firstSeen : {new} nouveaux articles, {len(stamps)} mémorisés")
