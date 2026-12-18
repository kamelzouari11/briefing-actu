#!/usr/bin/env python3
"""Briefing au fil de l'eau, par lots : seuls les articles apparus depuis le dernier lot passent par Claude.

  python3 incr.py prepare <data> <curseur>
      <curseur> : champ « cursor » du dernier document de la collection « batches »
      (« aucun » s'il n'y en a pas). Écrit new.txt et state.json.
      Affiche « NOUVEAUX: n ». Si n = 0, il n'y a rien à faire.

  python3 incr.py merge <data> <decisions.json>
      decisions.json : un résumé par nouvel article, du type
        [{"id": "...", "title": "...", "details": "...", "topic": "...", "topicLabel": "...", "score": 1-10,
          "regions": ["tech", "usa"]}]
      « regions » : rubrique(s) choisie(s) par Claude d'après le contenu, la principale d'abord
      (absente ou invalide : rubrique de la source). MANQUANTS liste les nouveaux sans résumé.
      Écrit un ou deux lots : b<date> (toutes rubriques sauf Tech & IA, 36 h) et b<date>t
      (Tech & IA, 72 h), chacun avec son fichier d'articles, ses fichiers de photos et son
      document batches/<LOT> (affichés dans un bloc « === LOT: … », adresses à compléter).

Plus aucune lecture de la base de la page n'est nécessaire : l'état tient dans le curseur
(date des données GitHub déjà traitées) et dans « firstSeen » (stamp.py, côté GitHub).
"""
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

REGIONS = ["tunisie", "france", "tech", "usa", "europe", "moyenorient", "afrique", "monde"]
MAX_AGE_H = {"tech": 72}
DEFAULT_AGE_H = 36
# Limite de nouveaux articles par passage : aucune (zéro perte). Après une longue
# interruption, le passage de rattrapage est simplement plus long.
MAX_CAND = None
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


def age_h(it):
    """Durée de vie : la plus longue de ses rubriques (72 h si Tech & IA en fait partie)."""
    regs = it.get("regions") or [it.get("region")]
    return max(MAX_AGE_H.get(r, DEFAULT_AGE_H) for r in regs)


def too_old(it):
    d = parse(it.get("date"))
    return d is not None and NOW - d > timedelta(hours=age_h(it))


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


def stamp(it):
    return it.get("firstSeen") or ""


def utc_z(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def prepare(data, cursor):
    feeds, items = feed_items(data)
    if not all("firstSeen" in it for it in items):
        sys.exit("ERREUR : feeds.json sans « firstSeen » (stamp.py n'a pas tourné côté GitHub).")
    cur = parse(cursor) if cursor and cursor.lower() not in ("aucun", "none", "null", "-") else None
    is_new = (lambda it: parse(stamp(it)) > cur) if cur else (lambda it: True)
    recent = [it for it in items if not too_old(it)]
    done = [it for it in recent if not is_new(it)]

    cand, auto_drop, kept_words = [], [], []
    for it in sorted((i for i in recent if is_new(i)),
                     key=lambda i: (not (Path(data) / "thumbs" / f"{i['id']}.json").exists(), i["date"] or "")):
        if MINOR.search(it["title"]):
            auto_drop.append(it["id"])
            continue
        w = norm_words(it["title"])
        if any(similar(w, k) for k in kept_words):
            auto_drop.append(it["id"])
            continue
        kept_words.append(w)
        cand.append(it)
    skipped = 0
    if MAX_CAND and len(cand) > MAX_CAND:
        cand.sort(key=lambda c: c["date"] or "", reverse=True)
        skipped = len(cand) - MAX_CAND
        auto_drop += [c["id"] for c in cand[MAX_CAND:]]
        cand = cand[:MAX_CAND]

    # Plus de tri par Claude : la liste des articles déjà traités n'est plus fournie.
    near = []
    lines = []
    lines += ["NOUVEAUX ARTICLES, groupés par rubrique de la source (indicative : la ou les rubriques "
              "sont à choisir d'après le contenu) (id | source | date heure de Tunis | titre — description ; * = photo) :"]
    for reg in REGIONS:
        regc = sorted((c for c in cand if c["region"] == reg), key=lambda c: c["date"] or "", reverse=True)
        if regc:
            lines.append(f"## {reg}")
        for c in regc:
            when = parse(c["date"]).astimezone(TUNIS).strftime("%d/%m %H:%M") if parse(c["date"]) else "?"
            star = "*" if (Path(data) / "thumbs" / f"{c['id']}.json").exists() else ""
            lines.append(f"{c['id']}{star} | {c['source']} | {when} | {c['title']} — {c['desc'][:220]}")
    Path("new.txt").write_text("\n".join(lines) + "\n")
    Path("state.json").write_text(json.dumps({"cand": [c["id"] for c in cand], "auto_drop": auto_drop,
                                              "cursor": feeds["generatedAt"]}))
    print(f"NOUVEAUX: {len(cand)} (écartés d'office : {len(auto_drop)} ; déjà traités : {len(done)}, "
          f"curseur précédent : {cursor or 'aucun'} ; "
          f"données GitHub du {feeds['generatedAt']})")


def score_of(d):
    """Importance de 1 à 10 pour la rubrique de l'article ; 0 si absente ou illisible."""
    try:
        return max(1, min(10, round(float(d.get("score")))))
    except (TypeError, ValueError):
        return 0


def regions_of(d, src):
    """Rubriques choisies par Claude (ordre gardé, sans doublon) ; sinon celle de la source."""
    raw = d.get("regions") or d.get("region") or []
    if isinstance(raw, str):
        raw = [raw]
    regs = []
    for r in raw if isinstance(raw, list) else []:
        r = str(r).strip().lower().replace("-", "").replace(" ", "")
        if r in REGIONS and r not in regs:
            regs.append(r)
    return regs or [src["region"]]


def merge(data, decisions_p):
    feeds, items = feed_items(data)
    by_id = {it["id"]: it for it in items}
    state = json.loads(Path("state.json").read_text())
    decisions = json.loads(Path(decisions_p).read_text()) if Path(decisions_p).exists() else []
    if isinstance(decisions, dict):
        decisions = decisions.get("keep", [])

    cand = set(state["cand"])
    added, photos, seen_ids = [], {}, set()
    for d in decisions:
        src = by_id.get(d.get("id"))
        if not src or d["id"] not in cand or d["id"] in seen_ids or not d.get("title"):
            continue
        seen_ids.add(d["id"])
        regs = regions_of(d, src)
        item = {"id": d["id"], "region": regs[0], "regions": regs, "title": d["title"], "details": d.get("details", ""),
                "topic": d.get("topic", ""), "topicLabel": d.get("topicLabel", ""),
                "score": score_of(d),
                "source": src["source"], "url": src["url"],
                "date": src.get("date") or NOW.isoformat(timespec="seconds")}
        p = Path(data) / "thumbs" / f"{d['id']}.json"
        if p.exists():
            try:
                img = json.loads(p.read_text()).get("img", "")
            except ValueError:
                img = ""
            if img.startswith("data:image/"):
                photos[d["id"]] = img
        item["thumb"] = d["id"] in photos
        added.append(item)
    added.sort(key=lambda it: it["date"], reverse=True)

    gen = parse(state["cursor"])
    base = "b" + gen.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S")
    for f in Path(".").glob("lot_*.json"):
        f.unlink()
    # Deux lots par passage, chacun avec sa propre fin de vie : Tech & IA (72 h, suffixe « t »)
    # et le reste (36 h). Ainsi un article Tech ne retient plus 3 jours un lot entier.
    groups = [(base, [it for it in added if "tech" not in it["regions"]]),
              (base + "t", [it for it in added if "tech" in it["regions"]])]
    groups = [g for g in groups if g[1]] or [(base, [])]
    home = Path.cwd()
    print(f"Gardés : {len(added)} sur {len(cand)} nouveaux ; photos : {len(photos)} ; "
          f"{dict((r, sum(1 for it in added if r in it['regions'])) for r in REGIONS)} ; "
          f"reclassés : {sum(1 for it in added if it['regions'] != [by_id[it['id']]['region']])}")
    missing = [i for i in state["cand"] if i not in seen_ids]
    print(f"MANQUANTS: {len(missing)}" + (f" ({','.join(missing)})" if missing else ""))
    print(f"LOTS: {len(groups)}")
    for lot, group in groups:
        # Le lot expire quand son article le plus récent sort du briefing (36 h, 72 h pour Tech & IA).
        ends = [parse(it["date"]) + timedelta(hours=age_h(it))
                for it in group if parse(it["date"])]
        expires = max(ends) if ends else NOW + timedelta(hours=2)
        # Photos en fichiers de 600 Ko au plus : la page ne charge que ceux des cartes affichées.
        chunks, cur, size = [], {}, 0
        for it in group:
            img = photos.get(it["id"])
            if not img:
                continue
            if cur and size + len(img) > 600_000:
                chunks.append(cur)
                cur, size = {}, 0
            cur[it["id"]] = img
            size += len(img)
            it["pf"] = len(chunks)
        if cur:
            chunks.append(cur)
        photo_files = []
        for i, c in enumerate(chunks, 1):
            f = home / f"lot_{lot}_photos_{i}.json"
            f.write_text(json.dumps(c))
            photo_files.append(str(f))
        items_f = home / f"lot_{lot}_items.json"
        if group:
            items_f.write_text(json.dumps({"lot": lot, "items": group}, ensure_ascii=False))
        doc = {"at": utc_z(NOW), "cursor": state["cursor"], "n": len(group), "expires": utc_z(expires),
               "items": "URL_ARTICLES" if group else None,
               "photos": [f"URL_PHOTOS_{i}" for i in range(1, len(chunks) + 1)]}
        print(f"=== LOT: {lot}")
        print(f"FICHIER_ARTICLES: {items_f if group else '(aucun)'}")
        for i, f in enumerate(photo_files, 1):
            print(f"FICHIER_PHOTOS_{i}: {f}")
        print(f"DOCUMENT: {json.dumps(doc)}")
    print(f"EXPIRÉS_AVANT: {utc_z(NOW)}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare" and len(sys.argv) in (3, 4):
        prepare(sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else "")
    elif cmd == "merge" and len(sys.argv) == 4:
        merge(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
