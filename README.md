# briefing-actu

Prépare les données du briefing d'actualité : un programme GitHub Actions lit les flux RSS,
télécharge les photos et publie sur la branche `data` (écrasée à chaque passage) :

- `feeds.txt` : liste compacte des articles récents, par rubrique ;
- `feeds.json` : mêmes articles avec liens et photos ;
- `thumbs/<id>.json` : miniatures JPEG en data URI ;
- `incr.py` : briefing au fil de l'eau (seuls les articles jamais vus passent par Claude) ;
- `build.py` : ancienne méthode d'assemblage (édition complète).

Passages : toutes les heures de 7 h 23 à 22 h 23 (heure de Tunis), ou à la demande (onglet Actions).
