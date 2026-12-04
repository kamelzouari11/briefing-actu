# briefing-actu

Prépare les données du briefing d'actualité : un programme GitHub Actions lit les flux RSS,
télécharge les photos et publie sur la branche `data` (écrasée à chaque passage) :

- `feeds.txt` : liste compacte des articles récents, par rubrique ;
- `feeds.json` : mêmes articles avec liens et photos ;
- `thumbs/<id>.json` : miniatures JPEG en data URI ;
- `build.py` : assemble l'édition à partir du choix de la tâche Claude.

Passages : toutes les heures à xx h 23 (UTC), ou à la demande (onglet Actions).
