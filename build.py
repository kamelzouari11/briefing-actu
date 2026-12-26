#!/usr/bin/env python3
"""Assemble l'édition à partir du choix de Claude et des données préparées par GitHub.

Usage : python3 build.py <dossier data> <selection.json> [ids_deja_en_base]

selection.json : un objet par rubrique, chaque rubrique étant la liste COMPLÈTE de ses
articles retenus, du plus au moins pertinent :
  {"tunisie": [
     {"id": "ab12cd34ef", "title": "...", "details": "...", "topic": "economie",
      "topicLabel": "Économie", "top": 2},            <- rédigé (les 12 premiers)
     "0f9e8d7c6b", "1a2b3c4d5e", ...                   <- simple id : texte d'origine
   ], "france": [...], ...}
  "top" : rang 1 à 6 pour les six nouvelles du Top (absent sinon).
  Un id du fichier absent de la sélection est écarté (doublon ou sujet mineur).
ids_deja_en_base : ids déjà présents dans la collection "thumbs", séparés par des virgules.

Écrit dans le dossier courant :
  edition.json        document complet pour briefings/latest
  thumbs_batch_N.txt  chemins des miniatures à écrire (tous les articles retenus), lots < 900 Ko
  keep_ids.txt        ids des miniatures à conserver dans la base
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REGIONS = ["tunisie", "france", "tech", "usa", "europe", "moyenorient", "afrique", "monde"]

data = Path(sys.argv[1])
selection = json.loads(Path(sys.argv[2]).read_text())
existing = set(filter(None, (sys.argv[3] if len(sys.argv) > 3 else "").split(",")))

feeds = json.loads((data / "feeds.json").read_text())
by_id = {it["id"]: it for lst in feeds["regions"].values() for it in lst}

items, unknown, seen, written = [], [], set(), []
for region in REGIONS:
    for sel in selection.get(region, []):
        sid = sel if isinstance(sel, str) else sel.get("id")
        src = by_id.get(sid)
        if not src or sid in seen:
            unknown.append(sid)
            continue
        seen.add(sid)
        item = {"id": sid, "region": region, "source": src["source"], "url": src["url"]}
        if src.get("date"):
            item["date"] = src["date"]
        if src.get("image"):
            item["image"] = src["image"]
        if isinstance(sel, dict) and sel.get("title") and sel.get("details"):
            item.update({k: sel.get(k, "") for k in ("title", "details", "topic", "topicLabel")})
            if sel.get("top"):
                item["top"] = True
                item["topRank"] = int(sel["top"])
            written.append(sid)
        else:
            item.update({"title": src["title"], "details": src["desc"], "original": True})
        items.append(item)

now = datetime.now(timezone(timedelta(hours=1))).replace(microsecond=0)
Path("edition.json").write_text(json.dumps({"updatedAt": now.isoformat(), "items": items}, ensure_ascii=False))

batches, cur, size, with_thumb = [], [], 0, []
for sid in (it["id"] for it in items):
    if (data / "thumbs" / f"{sid}.json").exists():
        with_thumb.append(sid)
    p = data / "thumbs" / f"{sid}.json"
    if sid in existing or not p.exists():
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
Path("keep_ids.txt").write_text(",".join(with_thumb))

per = {r: sum(1 for it in items if it["region"] == r) for r in REGIONS}
print(f"{len(items)} nouvelles dont {len(written)} rédigées, {sum(1 for i in items if i.get('top'))} en Top ; "
      f"par rubrique : {per}")
print(f"ids inconnus ou en double : {unknown or 'aucun'}")
print(f"Miniatures à écrire : {sum(len(b) for b in batches)} en {len(batches)} lot(s) ; "
      f"taille de l'édition : {Path('edition.json').stat().st_size // 1024} Ko ; "
      f"données GitHub du {feeds['generatedAt']}")
