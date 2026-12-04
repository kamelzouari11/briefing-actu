#!/usr/bin/env python3
"""Briefing au fil de l'eau : seuls les articles jamais vus passent par Claude.

  python3 incr.py prepare <data> <latest.json> <seen.json>
      Écrit new.txt (titres déjà publiés + nouveaux articles à trier) et state.json.
      Affiche « NOUVEAUX: n ». Si n = 0, il n'y a rien à faire.

  python3 incr.py merge <data> <latest.json> <seen.json> <decisions.json> [<bookmarks.json>]
      decisions.json : liste des articles GARDÉS, du type
        [{"id": "...", "region": "...", "title": "...", "details": "...",
          "topic": "...", "topicLabel": "..."}]
      Tout nouvel article absent de cette liste est considéré comme écarté.
      Écrit edition.json, seen_out.json, thumbs_batch_N.txt, delete_ids.txt.
      <bookmarks.json> (briefings/bookmarks, facultatif) : les favoris gardent leur miniature.

<latest.json> et <seen.json> sont les documents de la page (briefings/latest et
briefings/seen) tels que lus par ArtifactData ; un chemin absent vaut « vide ».
"""
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

REGIONS = ["tunisie", "france", "tech", "usa", "europe", "moyenorient", "afrique", "monde"]
MAX_PER_REGION = 48
MAX_AGE_H = {"tech": 72}
DEFAULT_AGE_H = 36
TUNIS = timezone(timedelta(hours=1))
NOW = datetime.now(timezone.utc)

MINOR = re.compile(
    r"horoscope|astrolog|bons? plans?|code promo|\bpromo\b|soldes|black friday|cyber monday|"
    r"meilleur prix|prix cass|à prix réduit|deal du jour|\bdeals? (of the|du)\b|coupon|discount code|promo code|"
    r"mots? (croisés|fléchés)|sudoku|\bquiz\b|wordle|loto|euromillions?|tirage du|"
    r"programme t(é|e)l(é|e)|que regarder|ce soir à la t(é|e)l(é|e)|"
    r"\b(meilleurs?|best) .{0,30}(à acheter|to buy)\b|\bon sale\b|% off\b",
    re.I)


def load_doc(path):
    p = Path(path)
    if not p.exists():
        return {}
    d = json.loads(p.read_text())
    return d.get("data", d) if isinstance(d, dict) else {}


def parse(iso):
    try:
        d = datetime.fromisoformat(iso)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def too_old(it):
    d = parse(it.get("date"))
    return d is not None and NOW - d > timedelta(hours=MAX_AGE_H.get(it.get("region"), DEFAULT_AGE_H))


def norm_words(title):
    t = unicodedata.normalize("NFKD", title.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {w for w in re.findall(r"[a-z0-9]{4,}", t)}


# Mots trop courants pour signaler à eux seuls un même événement.
STOP = set("""
avec dans pour plus sans sous selon entre après avant depuis contre cette ces leur leurs elle elles
sont être fait faire font tout tous toute toutes mais aussi encore très deux trois premier première
nouveau nouvelle nouveaux nouvelles comme quand alors dont chez vers
from with that this have will what when after over into about more than their they been were says said
year years first last week news live
""".split())


def key_words(title):
    return norm_words(title) - STOP


def similar(a, b):
    common = len(a & b)
    return common >= 4 and common / len(a | b) >= 0.5


def feed_items(data):
    feeds = json.loads((Path(data) / "feeds.json").read_text())
    return feeds, [it for lst in feeds["regions"].values() for it in lst]


def cache_of(latest):
    # Les anciens « textes d'origine » ne sont pas du travail de Claude : ils repassent en nouveaux.
    return [it for it in latest.get("items", []) if not it.get("original") and not too_old(it)]


def prepare(data, latest_p, seen_p):
    feeds, items = feed_items(data)
    latest, seen = load_doc(latest_p), set(load_doc(seen_p).get("ids", []))
    cache = cache_of(latest)
    known = seen | {it["id"] for it in cache}

    cand, auto_drop, kept_words = [], [], []
    for it in sorted(items, key=lambda i: (not (Path(data) / "thumbs" / f"{i['id']}.json").exists(), i["date"] or "")):
        if it["id"] in known or too_old(it):
            continue
        if MINOR.search(it["title"]):
            auto_drop.append(it["id"])
            continue
        w = norm_words(it["title"])
        if any(similar(w, k) for k in kept_words):
            auto_drop.append(it["id"])
            continue
        kept_words.append(w)
        cand.append(it)

    # Seuls les titres publiés qui partagent au moins deux mots significatifs avec un
    # nouvel article servent à repérer les doublons : la liste complète coûtait cher à relire.
    cand_words = [key_words(c["title"]) for c in cand]
    near = [it for it in cache if any(len(key_words(it["title"]) & w) >= 2 for w in cand_words)]
    lines = ["TITRES DÉJÀ PUBLIÉS PROCHES DES NOUVEAUX "
             "(ne garde pas un nouvel article qui raconte le même événement) :"]
    for reg in REGIONS:
        titles = [it["title"] for it in near if it["region"] == reg]
        if titles:
            lines.append(f"## {reg}")
            lines += [f"- {t}" for t in titles]
    if not near:
        lines.append("(aucun)")
    lines += ["", "NOUVEAUX ARTICLES (id | source | date heure de Tunis | titre — description ; * = photo) :"]
    for reg in REGIONS:
        regc = sorted((c for c in cand if c["region"] == reg), key=lambda c: c["date"] or "", reverse=True)
        if regc:
            lines.append(f"## {reg}")
        for c in regc:
            when = parse(c["date"]).astimezone(TUNIS).strftime("%d/%m %H:%M") if parse(c["date"]) else "?"
            star = "*" if (Path(data) / "thumbs" / f"{c['id']}.json").exists() else ""
            lines.append(f"{c['id']}{star} | {c['source']} | {when} | {c['title']} — {c['desc'][:220]}")
    Path("new.txt").write_text("\n".join(lines) + "\n")
    Path("state.json").write_text(json.dumps({"cand": [c["id"] for c in cand], "auto_drop": auto_drop}))
    print(f"NOUVEAUX: {len(cand)} (écartés d'office : {len(auto_drop)} ; en cache : {len(cache)}, "
          f"dont {len(near)} titres proches à comparer ; "
          f"données GitHub du {feeds['generatedAt']})")


def merge(data, latest_p, seen_p, decisions_p, bookmarks_p=""):
    feeds, items = feed_items(data)
    by_id = {it["id"]: it for it in items}
    latest, seen = load_doc(latest_p), set(load_doc(seen_p).get("ids", []))
    state = json.loads(Path("state.json").read_text())
    decisions = json.loads(Path(decisions_p).read_text())
    if isinstance(decisions, dict):
        decisions = decisions.get("keep", [])

    old_ids = {it["id"] for it in latest.get("items", [])}
    cache = cache_of(latest)
    cand = set(state["cand"])
    added = []
    for d in decisions:
        src = by_id.get(d.get("id"))
        if not src or d["id"] not in cand or not d.get("title"):
            continue
        reg = d.get("region") if d.get("region") in REGIONS else src["region"]
        item = {"id": d["id"], "region": reg, "title": d["title"], "details": d.get("details", ""),
                "topic": d.get("topic", ""), "topicLabel": d.get("topicLabel", ""),
                "source": src["source"], "url": src["url"],
                "date": src.get("date") or NOW.isoformat(timespec="seconds")}
        if src.get("image"):
            item["image"] = src["image"]
        item["thumb"] = (Path(data) / "thumbs" / f"{d['id']}.json").exists()
        added.append(item)

    pool = {it["id"]: it for it in cache + added}
    for it in pool.values():  # champs de l'ancienne « À la une », plus utilisés
        it.pop("top", None)
        it.pop("topRank", None)
        if not str(it.get("image", "http")).startswith("http"):
            it.pop("image", None)
    edition = []
    for reg in REGIONS:
        regl = sorted((it for it in pool.values() if it["region"] == reg),
                      key=lambda it: it.get("date") or "", reverse=True)
        edition += regl[:MAX_PER_REGION]
    edition.sort(key=lambda it: it.get("date") or "", reverse=True)
    new_ids = {it["id"] for it in edition}

    now = datetime.now(TUNIS).replace(microsecond=0)
    Path("edition.json").write_text(json.dumps({"updatedAt": now.isoformat(), "items": edition}, ensure_ascii=False))

    feed_ids = set(by_id)
    seen_out = (seen | cand | set(state["auto_drop"]) | old_ids | new_ids) & feed_ids
    Path("seen_out.json").write_text(json.dumps({"ids": sorted(seen_out), "updatedAt": now.isoformat()}))

    batches, cur, size = [], [], 0
    for it in added:
        p = Path(data) / "thumbs" / f"{it['id']}.json"
        if it["id"] not in new_ids or not p.exists():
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
    # Miniatures à supprimer : articles sortis du fil qui en avaient une
    # (« thumb » absent = ancien format, où presque tous en avaient une).
    # Les favoris (briefings/bookmarks) gardent la leur : la page la supprime quand on les retire.
    kept = {b.get("id") for b in load_doc(bookmarks_p).get("items", [])} if bookmarks_p else set()
    gone = sorted(it["id"] for it in latest.get("items", [])
                  if it["id"] not in new_ids and it["id"] not in kept and it.get("thumb", True))
    Path("delete_ids.txt").write_text(",".join(gone))

    per = {r: sum(1 for it in edition if it["region"] == r) for r in REGIONS}
    print(f"Ajoutées : {len(added)} sur {len(cand)} nouvelles ; retirées : {len(old_ids - new_ids)} ; total : {len(edition)} {per}")
    print(f"Miniatures à écrire : {sum(len(b) for b in batches)} en {len(batches)} lot(s) ; "
          f"à supprimer : {len(gone)} ; déjà vus mémorisés : {len(seen_out)}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare" and len(sys.argv) == 5:
        prepare(*sys.argv[2:5])
    elif cmd == "merge" and len(sys.argv) in (6, 7):
        merge(*sys.argv[2:])
    else:
        sys.exit(__doc__)
