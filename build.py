#!/usr/bin/env python3
"""Assemble l'édition à partir du choix de Claude et des données préparées par GitHub.

Usage : python3 build.py <dossier data> <selection.json> [ids_deja_en_base]

selection.json : [{"id", "region", "topic", "topicLabel", "top", "title", "details"}, ...]
  (l'id est celui de feeds.txt ; l'ordre est conservé, le Top doit être en tête)
ids_deja_en_base : ids de la collection "thumbs" déjà présents, séparés par des virgules.

Écrit dans le dossier courant :
  edition.json        document complet pour briefings/latest (url, source, image ajoutés)
  thumbs_batch_N.txt  chemins des miniatures à écrire, par lots de moins de 900 Ko
et affiche un résumé.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

data = Path(sys.argv[1])
selection = json.loads(Path(sys.argv[2]).read_text())
existing = set(filter(None, (sys.argv[3] if len(sys.argv) > 3 else "").split(",")))

feeds = json.loads((data / "feeds.json").read_text())
by_id = {it["id"]: it for lst in feeds["regions"].values() for it in lst}

items, unknown = [], []
for sel in selection:
    src = by_id.get(sel["id"])
    if not src:
        unknown.append(sel["id"])
        continue
    item = {k: sel[k] for k in ("id", "region", "topic", "topicLabel", "title", "details")}
    item["top"] = bool(sel.get("top"))
    item["source"] = src["source"]
    item["url"] = src["url"]
    if src.get("image"):
        item["image"] = src["image"]
    items.append(item)

now = datetime.now(timezone(timedelta(hours=1))).replace(microsecond=0)
Path("edition.json").write_text(json.dumps({"updatedAt": now.isoformat(), "items": items}, ensure_ascii=False))

batches, cur, size = [], [], 0
for it in items:
    p = data / "thumbs" / f"{it['id']}.json"
    if it["id"] in existing or not p.exists():
        continue
    n = p.stat().st_size
    if cur and size + n > 900_000:
        batches.append(cur)
        cur, size = [], 0
    cur.append(str(p.resolve()))
    size += n
if cur:
    batches.append(cur)
for old in Path(".").glob("thumbs_batch_*.txt"):
    old.unlink()
for i, b in enumerate(batches, 1):
    Path(f"thumbs_batch_{i}.txt").write_text("\n".join(b) + "\n")

keep = [it["id"] for it in items]
Path("keep_ids.txt").write_text(",".join(keep))
print(f"{len(items)} nouvelles ({sum(i['top'] for i in items)} en Top) ; ids inconnus : {unknown or 'aucun'}")
print(f"Miniatures à écrire : {sum(len(b) for b in batches)} en {len(batches)} lot(s) ; "
      f"sans photo : {sum(1 for it in items if not (data / 'thumbs' / (it['id'] + '.json')).exists())}")
print(f"Données GitHub générées le {feeds['generatedAt']}")
