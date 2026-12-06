# Changelog

Toutes les modifications notables sont documentées ici.
Format basé sur [Keep a Changelog](https://keepachangelog.com/fr/1.0.0/).

---

## [Unreleased]

---

## [1.17.1] - 2026-12-06

### Changed
- Refactor sans changement visible (sorties identiques vérifiées sur les EPG réels : 89 jeux de résultats, 10 391 lignes) :
  - nouveau module `programmes.py` (`prog_times`, `in_window`, `to_result`) : la conversion programme EPG → résultat, recopiée une dizaine de fois, n'existe plus qu'en un endroit (builders, recherche, chaîne, calendrier, alertes, catégories) ;
  - normalisation de texte unifiée dans `utils` (`strip_accents`, `normalize_text`, `compact_text`) à la place de 5 fonctions et d'imports de noms privés ;
  - `error_handler.report_failure` remplace 23 blocs « log + message d'erreur » (et ne plante plus si le message ne peut pas être modifié) ; `utils.country_of` et `senders.markdown_fns` remplacent des copies ;
  - imports inutilisés retirés (13 modules) ; 408 tests (#128)

---

## [1.17.0] - 2026-12-06

### Added
- Persistance de l'état entre redémarrages (`PicklePersistence`, `data/bot.pickle`, hors git) : utilisateurs connus, compteurs de commandes et données par utilisateur survivent aux déploiements (#57)
- `/stats` : top 10 des commandes les plus utilisées depuis le début du suivi ; `/nbusers` indique depuis quand les utilisateurs sont comptés (#59)
- `/broadcast <message>` (admin) : annonce à tous les utilisateurs connus, avec aperçu et confirmation ; envoi en tâche de fond (~20 msg/s), utilisateurs ayant bloqué le bot retirés de la liste (#58)
- `/favoris` : chaînes favorites par utilisateur (`ajouter`, `supprimer`, `liste`, 8 max) ; `/favoris` seul affiche le programme en cours et les 2 suivants sur chacune (#50)
- `/alerte <mot>` / `/alertes` : toutes les 15 min, le bot cherche dans les EPG déjà chargés les programmes TNT et sport qui commencent dans l'heure et prévient l'utilisateur en un seul message ; chaque programme n'est signalé qu'une fois. Nécessite `python-telegram-bot[job-queue]` (ajouté aux dépendances) (#51)
- `/live [pays]` et `/maintenant sport [pays]` pour le Royaume-Uni : `/live gb`, `/live gb darts direct` ; groupes de chaînes `sky` et `tnt` ; filtre de plusieurs mots et `direct` combinable avec une discipline (#109)
- Numéro d'épisode affiché après le titre (« · S6E5 ») partout où apparaissent les badges, y compris dans `/recherche` (qui gagne aussi 🆕 et 📡 Direct) (#110)
- `/semaine <chaîne>` : programme complet d'une chaîne (06h → 06h) pour le jour choisi (#55)
- `/categorie [pays] [type]` : programmes d'une catégorie EPG sur la journée, alias `jeunesse`, `doc`, `info`… ; sans argument, catégories les plus présentes du jour (#53)
- `/calendrier [pays] <titre>` : les 5 prochaines diffusions d'un programme, puis un fichier `.ics` (RFC 5545, rappel 15 min avant) pour l'agenda du téléphone (#112)
- Mode inline : `@<bot> <titre>` dans n'importe quelle conversation propose jusqu'à 20 programmes à partager (à activer dans @BotFather avec `/setinline`) (#111)
- Anti-flood : au-delà de 10 commandes ou clics en 30 s par utilisateur, les suivants sont ignorés avec un seul avertissement (admin et requêtes inline exemptés) (#56)
- `/film` enrichi via TMDB (optionnel, variable `TMDB_API_KEY`) : note ⭐ et année après le titre, synopsis TMDB quand celui de l'EPG est absent ou trop court. Correspondance prudente sur le titre, cache 7 jours, 5 requêtes en parallèle, 8 s maximum (#62)

### Fixed
- Identifiants de chaînes absents de l'EPG : en 🇬🇧, 7 chaînes gratuites sur 17 (BBC One, BBC Two, ITV…) et 4 chaînes sport sur 15 n'affichaient jamais rien (`/soir gb`, `/chaine bbc1`, `/sport gb`…). En 🇫🇷, C8 (fermée, remplacée par T18), L'Équipe et CANAL+ FORMULA 1 (absentes de l'EPG) et franceinfo (`franceinfo:.fr`). Tous les identifiants de `config.py` et du clavier de chaînes existent désormais dans les EPG

### Changed
- 402 tests au total
- Suggestions de chaînes factorisées (`utils.channel_suggestions`), communes à `/maintenant`, `/chaine`, `/prochain` et `/favoris`

---

## [1.16.0] - 2026-12-06

### Added
- Notification privée à l'admin (`ADMIN_USER_ID`) en cas d'erreur non gérée ou d'échec de chargement d'un EPG, puis quand le chargement est rétabli. Au plus un message par heure et par type d'erreur (les occurrences suivantes sont comptées), texte brut, tokens masqués (#113)

### Fixed
- `/sport` : les chaînes CANAL+LIVE* remplissaient la liste d'écrans génériques (« Vivez en direct les évènements de CANAL+ », ~72 % de leurs lignes) et d'écrans d'attente « A venir : … » / « Terminé : … » qui doublonnaient chaque événement. Ils sont désormais filtrés : 286 → 35 lignes CANAL+LIVE sur 4 jours, toutes des événements réels (#60)
- `/testepg` plantait à chaque appel (`requests` utilisé sans être importé) et, quand il marchait, bloquait tout le bot jusqu'à 15 s par pays (téléchargement synchrone). Réécrit en async avec `httpx` ; message d'erreur échappé en MarkdownV2 (#108)

### Changed
- Dépendances : versions majeures bornées (`python-telegram-bot>=22,<23`…), `httpx` déclaré explicitement, `requests` retiré (#116)
- CI en Python 3.12, comme la prod (#116)
- Déploiement : ne part plus qu'après le succès des tests sur `main` ; vérification que le bot est connecté à Telegram et stable 20 s après le redémarrage, sinon retour automatique à la version précédente (#114)
- Service plafonné en mémoire (`MemoryHigh=500M`, `MemoryMax=550M`, drop-in systemd versionné dans `deploy/systemd/` et installé par le déploiement) : une dérive ne tue plus que le bot (#115)
- 321 tests au total

---

## [1.15.1] - 2026-12-06

### Fixed
- Dates en anglais (« Friday 11 december ») dans les boutons de jour et les en-têtes : la locale `fr_FR` n'est pas installée sur le serveur de prod. Jours et mois sont désormais écrits en français dans le code (« Vendredi 11 décembre »), quelle que soit la configuration du système (#106)

### Changed
- 307 tests au total (#106)

---

## [1.15.0] - 2026-12-06

### Added
- `/sport` : bouton **📅 Les 7 prochains jours** quand une discipline ou `direct` est précisé (`/sport gb darts`, `/sport direct`…). Vue chronologique jour par jour, un même programme diffusé sur plusieurs chaînes tient en une ligne ; au-delà de 6 messages, la liste est tronquée avec un conseil pour l'affiner. Pas de bouton sans filtre : ~200 programmes par jour en 🇬🇧 (#104)

### Changed
- 304 tests au total (#104)

---

## [1.14.0] - 2026-12-06

### Added
- Badge **📡 Direct** sur les programmes diffusés en direct (balise XMLTV `<live/>`), partout où s'affiche le badge 🆕 : sport, `/live`, `/maintenant`, recherches… Bien renseigné dans l'EPG britannique (~60 directs sport par jour), rare dans l'EPG français (#102)
- Filtre `direct` (ou `live`) : `/sport gb darts direct`, `/sport direct`, `/live direct` n'affichent que les directs ; message dédié si l'EPG n'en signale aucun (#102)

### Changed
- Arbre EPG allégé : le marqueur `<live/>` est désormais conservé (#102)
- 293 tests au total (#102)

---

## [1.13.1] - 2026-12-06

### Fixed
- `/recherche` : le message « Mot-clé perdu » (bouton cliqué après un redémarrage) n'était pas échappé en MarkdownV2 → refusé par Telegram, l'utilisateur restait bloqué sur « Recherche… »

### Added
- Gestionnaire d'erreurs global : les incidents bénins (réseau Telegram passager, bouton expiré, message inchangé) ne laissent qu'une ligne en WARNING ; les vraies erreurs sont loggées avec traceback et visibles dans `/logs`. Fin des « No error handlers are registered »

### Changed
- Test statique de tous les textes MarkdownV2 écrits en dur (caractères réservés non échappés) + tests du gestionnaire d'erreurs — 280 tests au total

---

## [1.13.0] - 2026-12-06

### Added
- `/sport [pays] [discipline]` — filtre le sport du jour par discipline : `/sport tennis`, `/sport gb rugby`, `/sport f1`. Recherche dans le titre, la description et les catégories, sans accents ni majuscules ; alias `f1` → Formule 1 ; `foot` exclut le football américain ; message dédié si rien ne correspond (#98)
- `/live <discipline>` — lives en cours d'une discipline (`/live rugby`) (#98)

### Fixed
- `/live bein`, `/live rmc` (annoncés dans le README et l'aide) étaient ignorés et affichaient tout ; ajout de `/live eurosport` (#98)

### Changed
- +22 tests (normalisation, correspondance, filtres, callback) — 208 tests au total (#98)

---

## [1.12.2] - 2026-12-06

### Changed
- Empreinte mémoire de l'EPG divisée par ~3 : parsing en flux depuis le gzip (le XML décompressé n'est plus entièrement en mémoire) et arbre allégé — seuls les champs lus par le bot sont gardés (`title`, `desc`, `category`, marqueurs `new`/`episode-num`/`icon`) ; crédits, acteurs, dates, URLs d'icônes, attributs `lang` et indentation sont jetés ; chaînes répétées partagées. Sur les EPG réels : FR 206 → 90 Mo, GB 560 → 181 Mo, FR + GB au pic d'un rechargement 1459 → 431 Mo — l'EPG GB tient désormais sur le serveur de prod (885 Mo)
- Mémoire libérée rendue au système après chaque rechargement (`malloc_trim`)
- +5 tests (arbre allégé, chaînes partagées, taille) — 191 tests au total

---

## [1.12.1] - 2026-12-06

### Fixed
- Prod en panne depuis la 1.12.0 : le préchargement de FR **et** GB au démarrage dépassait la RAM du serveur (885 Mo, sans swap) → OOM killer en boucle. Seul FR est désormais préchargé ; GB reste chargé à la demande comme avant
- `PTBUserWarning` au démarrage : le préchargement passe par `epg_loader.start_preload()` au lieu de `Application.create_task`

### Security
- Le token du bot apparaissait en clair dans les logs (requêtes `httpx` en INFO), donc dans journalctl et dans les logs publics du workflow Deploy. Loggers `httpx`/`httpcore` passés en WARNING + filtre qui masque tout token Telegram dans les messages et tracebacks
- +8 tests (masquage du token, préchargement) — 186 tests au total

---

## [1.12.0] - 2026-12-06

### Changed
- Chargement EPG non bloquant : décompression + parsing XML + indexation dans un thread (`asyncio.to_thread`) — le bot reste réactif pendant les rechargements (#92)
- Verrou par pays dans `epg_loader` : N requêtes simultanées → un seul téléchargement (#92)
- Cache expiré servi immédiatement pendant le rechargement en arrière-plan (plus d'attente au rechargement horaire) ; EPG préchargés au démarrage ; pas de nouvelle tentative avant 5 min après un échec (#92)
- `parse_xmltv_time` mémoïsé, préchauffé au chargement, sans `strptime` — builders ~8× plus rapides (soirée 92 → 7 ms, sport 237 → 40 ms sur EPG de test) (#92)
- `/status`, `/cache`, `/stats`, `/memoire` : compteurs et taille lus dans le cache (fin des `findall` et `ET.tostring` sur tout le XML) (#92)
- +9 tests (chargement concurrent, boucle non bloquée, cache périmé, échecs) — 178 tests au total (#92)

### Fixed
- `/refresh` vidait le cache avant de recharger : en cas d'échec il ne restait plus d'EPG. L'ancien EPG est désormais conservé, ainsi que le snapshot des titres (#92)

---

## [1.11.0] - 2026-06-30

### Added
- `/prochain <chaine>` — affiche le programme en cours et le suivant d'une chaîne (suggestions fuzzy si nom inconnu) (#52)

### Changed
- Calculs purs des commandes admin extraits dans `admin_stats.py` (sans dépendance Telegram) : uptime, âge/expiration cache, top chaînes, qualité EPG — 25 tests unitaires, dont les bornes (total=0, cache expiré) (#77)
- Arithmétique de pagination de `/recherche` extraite dans `analytics.paginate` — 7 tests sur les bornes (page partielle finale, multiple exact, hors plage) (#78)

---

## [1.10.1] - 2026-06-30

### Changed
- +33 tests unitaires sur les fonctions pures jusqu'ici non couvertes : `format_programme` (#72), `is_epg_placeholder`/`get_categories`/`now_paris` (#73), getters `epg_loader` + `reset_cache` (#74), branche index-cache de `epg_query` (#75), fenêtre nuit de `build_nuit_results` (#76) — 137 tests au total

### CI
- Actions GitHub mises à jour pour Node 24 : `checkout@v5`, `setup-python@v6` — supprime le warning de dépréciation Node 20 (#80)

---

## [1.10.0] - 2026-06-30

### Fixed
- Troncature des messages longs : coupure sur fin de ligne dans 5 handlers (`/live`, `/resume`, `/soir5`, `/doublons`, sport en cours) — plus de span MarkdownV2 cassé (#40)
- `/sport gb` : le pays était ignoré (parsing fragile du `callback_data`) (#44)
- `/recherche` : `search_mot` nettoyé entre deux recherches — plus de pollution de session (#45)

### Changed
- `/doublons` et `/trending` utilisent l'index EPG — O(n) → O(1) par chaîne (#41)
- `/recherche` met ses résultats en cache (`user_data`) — pagination instantanée dès la 2e page (#42)
- `get_channels(root)` lu depuis le cache EPG dans tous les handlers (#43)
- Helper `make_fns(query)` — élimine ~9 paires de lambdas dupliquées dans `callbacks.py` (#46)
- Recherche extraite dans `epg_search.py` (module neutre) — fin des imports circulaires lazy (#47)
- Logiques `/doublons`, `/trending`, `/recherche` extraites dans `analytics.py` (testable) + 19 tests sur les bornes de fenêtre (#49)
- `_iter_progs` promu en `builders.iter_progs` (réutilisable) (#49)

### Docs
- README à jour : commandes v1.9.0, suppression des commandes fantômes, `httpx` (#65)

---

## [1.9.0] - 2026-06-30

### Fixed
- `/maintenant <chaine>` : suggestions fuzzy si le nom est inconnu (#38)
- `/sporttnt` : l'en-tête affiche désormais le nombre de programmes (#39)
- `import difflib` / `CH_ALIASES` déplacés en haut de `handlers_public.py` (#48)
- `/film gb` et `/series gb` : paramètre pays pris en compte (#54)
- `SEARCH_PAGE_SIZE` porté de 5 à 8 (#61)

---

## [1.8.0] - 2026-06-29

### Fixed
- `/sport` : l'en-tête affiche désormais le nombre de programmes trouvés (#24)
- `/chaine` : suggestions fuzzy via `difflib` si le nom saisi est inconnu (#25)

---

## [1.7.0] - 2026-06-29

### Added
- 13 tests unitaires pour `builders.py` : fenêtres horaires, filtres fillers, nouveautés, sport, live en cours (#26)
- 11 tests unitaires pour `senders.py` : blocs vides, débordement multi-messages, tags inédits (#27)

---

## [1.6.0] - 2026-06-29

### Changed
- Index EPG par `channel_id` construit une fois au chargement — tous les builders passent de O(n×nb_chaînes) à O(nb_chaînes)
- `/resume` : 27 scans O(n) → 27 lookups O(1) dans l'index
- `/soir5` : 5 scans complets → itération directe par chaîne
- `get_channels()` n'est plus reconstruit à chaque commande — lu depuis le cache
- `import httpx` déplacé en lazy import dans `load_epg()` (ne casse plus les tests)

---

## [1.5.0] - 2026-06-29

### Fixed
- `BOT_VERSION` mis à jour `1.1` → `1.4.0` (affiché dans `/version` et `/admin`)
- Suppression de `import requests` inutilisé dans `handlers_admin.py`
- Suppression des doubles `logger.exception()` dans les blocs `except`
- Pagination `/recherche` : `callback_data` ne contient plus le mot-clé — plus de risque de dépasser la limite Telegram de 64 bytes
- Troncature des messages longs : coupure sur fin de ligne pour éviter de couper un span MarkdownV2
- `/trending` : les émissions déjà commencées sont désormais incluses dans le comptage

---

## [1.4.0] - 2026-06-29

### Added
- `/sporttnt` — Sport du jour sur les chaînes TNT FR (détection par catégorie EPG)

---

## [1.3.1] - 2026-06-29

### Fixed
- `epg_loader` : `httpx` ne suivait pas les redirects HTTP 302 du serveur EPG — toutes les commandes renvoyaient une erreur

---

## [1.3.0] - 2026-06-29

### Added
- 12 tests unitaires pour `builders.py` (fenêtres horaires, filtres fillers, nouveautés)

### Changed
- Migration `MarkdownV2` : tous les messages Telegram — formatage fiable même sur les titres avec caractères spéciaux
- `/aide` reorganisée par catégorie (Maintenant, Soirée, Genre, Recherche, Tendances)
- Erreurs internes loggées et masquées à l'utilisateur (message générique)

---

## [1.2.4] - 2026-06-29

### Changed
- `epg_loader` : passage de `requests` (synchrone) à `httpx` async — le bot ne bloque plus l'event loop pendant le rechargement EPG

---

## [1.2.3] - 2026-06-29

### Changed
- Suppression de l'emoji `🕐` répété sur chaque ligne de programme (lisibilité)
- Durée et temps restant déplacés en fin de ligne en italique
- Séparateur de chaîne uniformisé dans tous les messages

---

## [1.2.2] - 2026-06-29

### Fixed
- Commandes publiques désormais visibles en premier dans le menu admin (BotFather scope)

---

## [1.2.1] - 2026-06-29

### Fixed
- Suppression des 7 commandes fantômes déclarées dans BotFather sans handler (`couverture`, `manquantes`, `chainesorphelines`, `cherche_id`, `debug`, `blacklist`, `diff`)

---

## [1.2] - 2026-06-29

### Added
- 49 tests unitaires pytest couvrant `utils.py` et `epg_query.py`
- GitHub Actions CI : pipeline de tests automatique sur push/PR vers `main` et `develop`

---

## [1.1] - 2026-06-29

### Added
- `/prime [pays]` — Prime time 20h–22h30
- `/demain` — Programme de demain soir (raccourci direct)
- `/nuit` — Programme de la nuit 00h–06h
- `/resume` — Résumé compact des chaînes TNT en ce moment
- `/soir5` — Aperçu des 5 prochains soirs (vedettes TNT)
- `/doublons` — Programmes en doublon sur la TNT (6h glissantes)
- `/trending` — Titres diffusés plusieurs fois dans les 24h
- `/chaine <nom>` — Prochains programmes d'une chaîne
- `/chaines` — Parcourir toutes les chaînes (paginé, FR/GB)
- `/recherche <mot>` — Recherche full-text dans l'EPG (paginée, FR/GB/Tous)
- `build_maintenant_sport()`, `build_nouveautes_tnt()`, `build_prime_results()`, `build_nuit_results()` dans `builders.py`

### Fixed
- Crash sur `/recherche` et la pagination de recherche (`_do_recherche` manquante)

### Changed
- Builders EPG centralisés dans `builders.py` (suppression des boucles EPG inline dans `handlers_public` et `callbacks`)
- `callback_admin_logs` déplacée de `handlers_admin` → `callbacks`
- `format_programme` déplacée de `epg_query` → `senders`
- `CH_ALIASES` déplacé de `utils` → `config`
- `.replace("FR - ", "").strip()` remplacé par `clean_name()` dans `builders`

### Removed
- Notification Telegram dans `epg_loader` (découplage loader / bot)
- `set_app()` / `get_app()` supprimés de `epg_loader`

---

## [1.0] - 2026-06-29

### Added
- Architecture modulaire : `config`, `epg_loader`, `epg_query`, `builders`, `senders`, `keyboards`, `handlers_public`, `handlers_admin`, `callbacks`, `state`, `decorators`, `logger_utils`, `utils`
- Support EPG France 🇫🇷 (27 chaînes TNT + 60+ chaînes sport)
- Support EPG Royaume-Uni 🇬🇧 (17 chaînes FTA + 15+ chaînes sport)
- Cache EPG avec TTL 1h et snapshot diff
- Logging en mémoire circulaire
- 20+ commandes utilisateur : `/maintenant`, `/soir`, `/film`, `/series`, `/sport`, `/live`, `/nouveautes`
- 25+ commandes admin : monitoring, cache, statistiques, debugging
