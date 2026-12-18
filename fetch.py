#!/usr/bin/env python3
"""Lit les flux RSS du briefing, récupère les photos et prépare les miniatures.

Sortie (dossier passé en argument, par défaut ./out) :
  feeds.json         articles récents par rubrique (id, title, url, date, desc, source, hasThumb)
  thumbs/<id>.json   {"img": "data:image/jpeg;base64,...", "src": "<url image>"}
                     même format que la collection "thumbs" de la page.
"""
import base64
import concurrent.futures as cf
import hashlib
import html
import io
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests
from PIL import Image

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
TIMEOUT = 20
MAX_AGE_H = {"default": 26, "tech": 50}
MAX_PER_FEED = 10
THUMB_W = 400
THUMB_Q = 68

FEEDS = {
    "tunisie": [
        ("Mosaïque FM", "https://www.mosaiquefm.net/fr/rss"),
        ("Babnet", "https://www.babnet.net/rss.php"),
        ("Business News", "https://www.businessnews.com.tn/rss"),
        ("Webdo", "https://www.webdo.tn/fr/feed/"),
        ("La Presse", "https://lapresse.tn/feed/"),
        ("Kapitalis", "https://kapitalis.com/tunisie/feed/"),
        ("African Manager", "https://africanmanager.com/feed/"),
        ("Tunisie Focus", "https://www.tunisiefocus.com/feed/"),
        ("Leaders", "https://www.leaders.com.tn/rss"),
        ("Réalités", "https://www.realites.com.tn/fr/feed/"),
    ],
    "france": [
        ("Le Monde", "https://www.lemonde.fr/rss/une.xml"),
        ("franceinfo", "https://www.francetvinfo.fr/titres.rss"),
        ("Le Figaro", "https://www.lefigaro.fr/rss/figaro_actualites.xml"),
        ("France 24", "https://www.france24.com/fr/france/rss"),
        ("20 Minutes", "https://www.20minutes.fr/feeds/rss-une.xml"),
        ("RFI", "https://www.rfi.fr/fr/france/rss"),
        ("Libération", "https://www.liberation.fr/arc/outboundfeeds/rss-all/?outputType=xml"),
        ("L'Express", "https://www.lexpress.fr/arc/outboundfeeds/rss/alaune.xml"),
        ("BFMTV", "https://www.bfmtv.com/rss/news-24-7/"),
    ],
    "tech": [
        ("Numerama", "https://www.numerama.com/feed/"),
        ("Frandroid", "https://www.frandroid.com/feed"),
        ("Les Numériques", "https://www.lesnumeriques.com/rss.xml"),
        ("Journal du Geek", "https://www.journaldugeek.com/feed/"),
        ("Siècle Digital", "https://siecledigital.fr/feed/"),
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("TechCrunch", "https://techcrunch.com/feed/"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
        ("MIT Technology Review", "https://www.technologyreview.com/feed/"),
        ("Wired", "https://www.wired.com/feed/rss"),
        ("Le Monde", "https://www.lemonde.fr/pixels/rss_full.xml"),
    ],
    "usa": [
        ("NPR", "https://feeds.npr.org/1001/rss.xml"),
        ("BBC", "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml"),
        ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/US.xml"),
        ("ABC News", "https://abcnews.go.com/abcnews/usheadlines"),
        ("CBS News", "https://www.cbsnews.com/latest/rss/main"),
        ("The Hill", "https://thehill.com/news/feed/"),
        ("RFI", "https://www.rfi.fr/fr/am%C3%A9riques/rss"),
        ("Le Monde", "https://www.lemonde.fr/ameriques/rss_full.xml"),
    ],
    "europe": [
        ("Euronews", "https://www.euronews.com/rss?level=theme&name=news"),
        ("BBC", "https://feeds.bbci.co.uk/news/world/europe/rss.xml"),
        ("France 24", "https://www.france24.com/fr/europe/rss"),
        ("RFI", "https://www.rfi.fr/fr/europe/rss"),
        ("Le Monde", "https://www.lemonde.fr/europe/rss_full.xml"),
    ],
    "moyenorient": [
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
        ("BBC", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml"),
        ("France 24", "https://www.france24.com/fr/moyen-orient/rss"),
        ("RFI", "https://www.rfi.fr/fr/moyen-orient/rss"),
        ("Le Monde", "https://www.lemonde.fr/proche-orient/rss_full.xml"),
    ],
    "afrique": [
        ("RFI", "https://www.rfi.fr/fr/afrique/rss"),
        ("France 24", "https://www.france24.com/fr/afrique/rss"),
        ("BBC", "https://feeds.bbci.co.uk/news/world/africa/rss.xml"),
        ("Jeune Afrique", "https://www.jeuneafrique.com/feed/"),
        ("AllAfrica", "https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf"),
        ("Le Monde", "https://www.lemonde.fr/afrique/rss_full.xml"),
    ],
    "monde": [
        ("Le Monde", "https://www.lemonde.fr/international/rss_full.xml"),
        ("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("Le Figaro", "https://www.lefigaro.fr/rss/figaro_international.xml"),
        ("RFI", "https://www.rfi.fr/fr/monde/rss"),
    ],
}

session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"})


def clean(text, limit=400):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rsplit(" ", 1)[0] + "…" if len(text) > limit else text


def entry_image(e):
    for key in ("media_content", "media_thumbnail"):
        for m in e.get(key) or []:
            if m.get("url"):
                return m["url"]
    for l in e.get("links") or []:
        if l.get("rel") == "enclosure" and (l.get("type") or "image").startswith("image"):
            return l.get("href")
    for e2 in e.get("enclosures") or []:
        if (e2.get("type") or "image").startswith("image") and e2.get("href"):
            return e2["href"]
    blob = " ".join([e.get("summary") or ""] + [c.get("value", "") for c in e.get("content") or []])
    m = re.search(r'<img[^>]+src=["\']([^"\']+)', blob)
    return html.unescape(m.group(1)) if m else None


def entry_date(e):
    for key in ("published_parsed", "updated_parsed"):
        t = e.get(key)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return None


def read_feed(region, source, url, now):
    try:
        r = session.get(url, timeout=TIMEOUT)
        r.raise_for_status()
        f = feedparser.parse(r.content)
    except Exception as exc:  # noqa: BLE001
        return region, source, url, [], f"{type(exc).__name__}: {exc}"[:120]
    max_age = timedelta(hours=MAX_AGE_H.get(region, MAX_AGE_H["default"]))
    items = []
    for e in f.entries:
        link = e.get("link")
        title = clean(e.get("title"), 200)
        if not link or not title:
            continue
        d = entry_date(e)
        if d and now - d > max_age:
            continue
        items.append({
            "id": hashlib.sha1(link.encode()).hexdigest()[:10],
            "region": region,
            "source": source,
            "title": title,
            "url": link,
            "date": d.isoformat() if d else None,
            "desc": clean(e.get("summary")),
            "image": web_url(entry_image(e)),
        })
        if len(items) >= MAX_PER_FEED:
            break
    return region, source, url, items, None if items or f.entries else "flux vide"


def web_url(u):
    """Adresse d'image exploitable, sinon None (certains flux donnent « undefined »)."""
    return u if isinstance(u, str) and re.match(r"https?://", u) else None


def og_image(url):
    try:
        r = session.get(url, timeout=TIMEOUT)
        head = r.text[:200_000]
    except Exception:  # noqa: BLE001
        return None
    for pat in (r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
                r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)'):
        m = re.search(pat, head, re.I)
        if m:
            return web_url(requests.compat.urljoin(url, html.unescape(m.group(1))))
    return None


def make_thumb(item, out):
    src = item["image"] or og_image(item["url"])
    if not src:
        return False
    try:
        r = session.get(src, timeout=TIMEOUT, headers={"Referer": item["url"]})
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content))
        im = im.convert("RGB")
        if im.width < 120:
            return False
        if im.width > THUMB_W:
            im = im.resize((THUMB_W, round(im.height * THUMB_W / im.width)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=THUMB_Q, optimize=True, progressive=True)
    except Exception:  # noqa: BLE001
        return False
    data = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    (out / "thumbs" / f"{item['id']}.json").write_text(json.dumps({"img": data, "src": src}))
    item["image"] = src
    return True


REGION_NAMES = {"tunisie": "TUNISIE", "france": "FRANCE", "tech": "TECH & IA", "usa": "ÉTATS-UNIS",
                "europe": "EUROPE", "moyenorient": "MOYEN-ORIENT", "afrique": "AFRIQUE", "monde": "MONDE"}
TUNIS = timezone(timedelta(hours=1))


def write_txt(path, result):
    """Version compacte pour Claude : une ligne par article, sans liens ni images."""
    lines = [f"Généré le {datetime.fromisoformat(result['generatedAt']).astimezone(TUNIS):%d/%m %H:%M} (heure de Tunis). "
             "Format : id | source | date heure | titre — description. * = photo disponible.", ""]
    for reg, items in result["regions"].items():
        lines.append(f"## {REGION_NAMES[reg]} ({reg})")
        for it in items:
            when = datetime.fromisoformat(it["date"]).astimezone(TUNIS).strftime("%d/%m %H:%M") if it["date"] else "?"
            desc = it["desc"][:220]
            lines.append(f"{it['id']}{'*' if it['hasThumb'] else ''} | {it['source']} | {when} | {it['title']} — {desc}")
        lines.append("")
    path.write_text("\n".join(lines))


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
    (out / "thumbs").mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    t0 = time.time()

    jobs = [(reg, src, url) for reg, lst in FEEDS.items() for src, url in lst]
    regions = {reg: [] for reg in FEEDS}
    report = []
    seen = set()
    with cf.ThreadPoolExecutor(16) as ex:
        for reg, src, url, items, err in ex.map(lambda j: read_feed(*j, now), jobs):
            report.append({"region": reg, "source": src, "url": url, "count": len(items), "error": err})
            for it in items:
                if it["id"] not in seen:
                    seen.add(it["id"])
                    regions[reg].append(it)

    all_items = [it for lst in regions.values() for it in lst]
    with cf.ThreadPoolExecutor(24) as ex:
        ok = list(ex.map(lambda it: make_thumb(it, out), all_items))
    for it, good in zip(all_items, ok):
        it["hasThumb"] = good
    for lst in regions.values():
        lst.sort(key=lambda it: it["date"] or "", reverse=True)

    result = {
        "generatedAt": now.isoformat(timespec="seconds"),
        "seconds": round(time.time() - t0, 1),
        "count": len(all_items),
        "thumbs": sum(ok),
        "feeds": report,
        "regions": regions,
    }
    (out / "feeds.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    write_txt(out / "feeds.txt", result)
    failed = [f"{r['source']} ({r['region']}): {r['error']}" for r in report if r["error"]]
    print(f"{len(all_items)} articles, {sum(ok)} miniatures, {result['seconds']} s")
    print("Flux en échec :", "; ".join(failed) or "aucun")


if __name__ == "__main__":
    main()
