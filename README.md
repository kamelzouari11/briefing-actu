# briefing-actu

Prépare les données du briefing d'actualité : un programme GitHub Actions lit les flux RSS,
télécharge les photos et publie sur la branche `data` (écrasée à chaque passage) :

- `feeds.txt` : liste compacte des articles récents, par rubrique ;
- `feeds.json` : mêmes articles avec liens et photos ;
- `thumbs/<id>.json` : miniatures JPEG en data URI ;
- `firstseen.json` : date de première apparition de chaque article (`stamp.py`, reprise d'un passage à l'autre) ;
- `incr.py` : briefing au fil de l'eau par lots : la routine Claude traite les articles apparus depuis son dernier lot (curseur), envoie le lot comme fichiers de la page et l'inscrit dans la collection `batches` ;
- `build.py` : ancienne méthode d'assemblage (édition complète).

Passages : toutes les heures de 7 h 37 à 22 h 37 (heure de Tunis), ou à la demande (onglet Actions).
