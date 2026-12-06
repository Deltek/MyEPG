# 📺 MyEPG — Bot Programme TV Telegram

Un bot Telegram intelligent pour consulter les programmes TV en temps réel. Accès aux EPG (Electronic Program Guides) France et Royaume-Uni avec filtrage avancé (films, séries, sport, inédits).

## ✨ Fonctionnalités

### 📡 Consultations EPG
- **`/maintenant [chaîne|sport]`** — Programme en direct (par pays ou chaîne, suggestions fuzzy si nom inconnu)
- **`/soir`** — Soirée TNT FR (19h-00h)
- **`/prime [pays]`** — Prime time 20h-22h30
- **`/demain`** — Programme de demain soir
- **`/nuit`** — Programmes nuit 00h-06h

### 🎬 Filtres Spécialisés
- **`/film [pays]`** — Films de la soirée (FR/GB)
- **`/series [pays]`** — Séries de la soirée (FR/GB)
- **`/sport [pays] [discipline] [direct]`** — Sports du jour (FR/GB), filtrable par discipline (`/sport tennis`, `/sport gb rugby`, `/sport f1`) et limitable aux directs (`/sport gb darts direct`). Avec un filtre, le bouton **📅 Les 7 prochains jours** affiche toute la semaine, jour par jour
- **`/sporttnt`** — Sport du jour sur les chaînes TNT FR
- **`/live [filtre]`** — Lives en cours, filtrés par groupe de chaînes (`canal`, `bein`, `rmc`, `eurosport`), par discipline (`/live tennis`) ou aux seuls directs (`/live direct`) ; aussi pour le Royaume-Uni (`/live gb`, `/live gb darts direct`, groupes `sky` et `tnt`)

Les programmes diffusés en direct (balise XMLTV `<live/>`) portent le badge **📡 Direct**. L'EPG britannique le renseigne bien ; l'EPG français beaucoup moins.
- **`/nouveautes`** — Programmes inédits

### 📊 Résumés & Analyses
- **`/resume`** — Résumé compact en ce moment
- **`/soir5`** — Les 5 prochains soirs (vedettes)
- **`/doublons`** — Programmes en doublon TNT (6h)
- **`/trending`** — Titres tendance du jour
- **`/chaine <nom>`** — Prochains programmes d'une chaîne (suggestions fuzzy si nom inconnu)
- **`/chaines`** — Parcourir toutes les chaînes
- **`/recherche <mot>`** — Recherche full-text (8 résultats par page)
- **`/semaine <chaîne>`** — Programme complet d'une chaîne (06h → 06h) pour le jour choisi parmi les 7 prochains
- **`/categorie [pays] [type]`** — Programmes d'une catégorie EPG sur la journée (`documentaire`, `jeunesse`, `/categorie gb comedy`) ; sans argument, liste les catégories du jour
- **`/calendrier [pays] <titre>`** — Prochaines diffusions d'un programme, puis fichier `.ics` à ouvrir dans ton agenda (rappel 15 min avant)
- **Mode inline** — Tape `@<bot> <titre>` (ou `@<bot> gb darts`) dans n'importe quelle conversation pour partager un programme. À activer une fois dans @BotFather : `/setinline`
- **`/favoris`** — Tes chaînes favorites (`/favoris ajouter tf1`, `supprimer`, `liste`) : en ce moment et à suivre sur chacune, jusqu'à 8 chaînes
- **`/alerte <mot>`** — Message privé quand un programme contenant ce mot commence dans l'heure (chaînes TNT et sport, vérification toutes les 15 min) ; `/alertes` pour la liste, `/alerte supprimer <mot>`

### 🔧 Admin (réservé)
- **`/admin`** — Panneau de contrôle
- **`/status`** — Vue synthétique
- **`/cache`** — État du cache EPG
- **`/refresh [pays]`** — Forcer rechargement
- **`/logs`** — Dernières erreurs
- **`/stats`** — Statistiques EPG et commandes les plus utilisées
- Et 10+ autres commandes...

---

## 🏗️ Architecture Modulaire

### Structure des Fichiers

```
myepg/
├── config.py              # Configuration (tokens, chaînes, constantes)
├── logger_utils.py        # Logging en mémoire circulaire
├── utils.py               # Utilitaires (parsing, nettoyage, détection)
├── epg_loader.py          # Chargement & cache EPG (index channel_id → programmes)
├── epg_query.py           # Requêtes EPG (extraction, formatage)
├── builders.py            # Construction résultats filtrés
├── senders.py             # Formatage & envoi messages Telegram
├── keyboards.py           # Claviers Telegram inline
├── decorators.py          # Décorateurs (admin_only, etc.)
├── state.py               # État global (utilisateurs, temps démarrage)
├── handlers_public.py     # Handlers commandes publiques
├── handlers_admin.py      # Handlers commandes admin
├── callbacks.py           # Gestionnaires de callbacks inline
├── main.py                # Point d'entrée du bot
└── requirements.txt       # Dépendances
```

### Dépendances Entre Modules

```
config.py
  ├── utils.py
  ├── epg_loader.py
  │   └── logger_utils.py
  ├── keyboards.py
  ├── builders.py
  │   └── epg_query.py
  ├── senders.py
  ├── handlers_public.py
  └── state.py
```

---

## 🚀 Installation

### 1. Cloner le repository

```bash
git clone https://github.com/Deltek/MyEPG.git
cd MyEPG
```

### 2. Créer un environnement Python

```bash
python3 -m venv venv
source venv/bin/activate  # Linux/Mac
# ou
venv\Scripts\activate  # Windows
```

### 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

### 4. Configurer les variables d'environnement

```bash
export BOT_TOKEN="votre_token_telegram"
export ADMIN_USER_ID="votre_user_id"
```

Ou créer un fichier `.env` :

```env
BOT_TOKEN=votre_token_telegram
ADMIN_USER_ID=votre_user_id
```

### 5. Lancer le bot

```bash
python3 main.py
```

---

## 📋 Configuration

### Variables d'Environnement

| Variable | Type | Description |
|----------|------|-------------|
| `BOT_TOKEN` | string | Token Telegram (obtenu via @BotFather) |
| `ADMIN_USER_ID` | int | User ID de l'administrateur (pour `/admin` et autres commandes) |
| `TMDB_API_KEY` | string | *Optionnel.* Clé API v3 ou jeton v4 [TMDB](https://www.themoviedb.org/settings/api) : `/film` affiche note, année et synopsis des films |
| `DATA_DIR` | chemin | *Optionnel.* Dossier des données persistantes (défaut : `data/`) |

### Configuration Python (`config.py`)

```python
CACHE_TTL        = 3600  # Cache EPG expire après 1h
PAGE_SIZE        = 20    # Résultats par page (listes chaînes)
SEARCH_PAGE_SIZE = 8     # Résultats par page (recherche)
```

---

## 🌍 Sources EPG Supportées

### France 🇫🇷
- **URL** : `https://iptv-epg.org/files/epg-fr.xml.gz`
- **Chaînes TNT** : 27 chaînes (TF1, France 2, M6, Arte, etc.)
- **Chaînes Sport** : 60+ chaînes (Eurosport, beIN, RMC Sport, L'Équipe, etc.)

### Royaume-Uni 🇬🇧
- **URL** : `https://iptv-epg.org/files/epg-gb.xml.gz`
- **Chaînes FTA** : 17 chaînes (BBC, ITV, Channel 4/5, etc.)
- **Chaînes Sport** : 15+ chaînes (Sky Sports, TNT Sports, Eurosport, etc.)

---

## 🧠 Logique de Détection

### Films
- Catégorie "film" ou durée ≥ 75 minutes
- Exclut les séries (pas d'episode-num)

### Séries
- Catégorie "série", "sitcom", "soap"
- Ou contient pattern S##E## ou "saison #"

### Sports
- Chaînes sport + filtrage fillers
- Détecte placeholders EPG
- Exclut les annonces génériques

### Inédits
- Filtre `<new/>` EPG
- Exclut news, météo, jeux TV récurrents
- Sport : exclut fillers sport

---

## 🔄 Flux de Données

```
EPG Source (gzip XML)
        ↓
    load_epg() [cache 1h, index channel_id → programmes]
        ↓
    builders.build_*() [filtrage O(1) par chaîne]
        ↓
    senders.send_*() [formatage MarkdownV2]
        ↓
    Telegram API
        ↓
    Utilisateur 📱
```

---

## 📦 Dépendances

Versions majeures bornées dans `requirements.txt` ; testé en Python 3.12 (comme la prod).

- **`python-telegram-bot`** (22.x) — Bot Telegram async
- **`httpx`** — Téléchargement EPG async
- **`psutil`** — Monitoring mémoire
- **`python-dotenv`** — Variables `.env`

### Installation complète

```bash
pip install -r requirements.txt
```

---

## 🚢 Déploiement

Le workflow `Deploy` tourne sur le runner auto-hébergé du serveur, **après le succès des tests** sur `main` (ou à la main via *Run workflow*) :

1. avance le dépôt du serveur sur le commit testé et installe les dépendances ;
2. installe `deploy/systemd/myepg-memory.conf` dans `/etc/systemd/system/myepg.service.d/` : plafond mémoire du service (`MemoryHigh=500M`, `MemoryMax=550M`), pour qu'une dérive ne tue que le bot et non toute la machine (885 Mo, sans swap) ;
3. redémarre le service, puis `deploy/healthcheck.sh` vérifie que le bot s'est connecté à Telegram et qu'il tient 20 s sans redémarrer ;
4. en cas d'échec, **revient à la version précédente** et le workflow échoue.

Les logs du workflow sont publics : aucune ligne du journal n'y est affichée.

Anti-flood : au-delà de 10 commandes ou clics en 30 s, un utilisateur est mis en pause quelques secondes (l'admin n'est pas limité).

L'état du bot (utilisateurs connus, compteurs de commandes, données par utilisateur) est sauvegardé dans `data/bot.pickle` (hors git, variable `DATA_DIR` pour le déplacer) : il survit aux redémarrages et aux déploiements.

---

## 🐛 Troubleshooting

### "BOT_TOKEN non défini"
```bash
export BOT_TOKEN="YOUR_TOKEN"
echo $BOT_TOKEN  # Vérifier
```

### Cache EPG expiré
Le bot recharge automatiquement après 1 heure. Force : `/refresh`

### Performance lente
- Vérifier mémoire : `/memoire` (admin)
- Forcer GC : `/gc` (admin)

---

## 📊 Commandes Admin

### Monitoring
- `/status` — Vue synthétique (uptime, cache, erreurs)
- `/ping` — Latence
- `/memoire` — Utilisation mémoire
- `/logs` — Dernières erreurs

### EPG
- `/cache` — État du cache
- `/stats` — Statistiques EPG + top 10 des commandes
- `/testepg [pays]` — Tester source EPG
- `/refresh [pays]` — Recharger cache

### Chaînes
- `/top [pays]` — Top 10 chaînes

### Utilitaires
- `/gc` — Garbage collection
- `/nbusers` — Utilisateurs distincts (conservés entre redémarrages)
- `/broadcast <message>` — Annonce à tous les utilisateurs, après aperçu et confirmation

---

## 🎨 Format Messages

### Programme En Direct
```
🔴 ▶️ Titre du Programme 🆕
🕐 20:00–22:30  ⏱ 2h30
📝 Description courte...
⏭ À 22:30 : Prochain titre
```

### Sport
```
🔴 20:00–22:30 ⏱ 2h30  Titre Match ⚠️
   📝 Description courte...
```

### Résultat Recherche
```
📺 **Chaîne**  🕐 01/01 20:00–22:30
▶️ Titre du Programme
   📝 Description...
```

---

## 🤝 Contribution

Les contributions sont bienvenues ! Pour contribuer :

1. Fork le repo
2. Créer une branche `feature/ma-feature`
3. Commit les changements
4. Push et créer une Pull Request

---

## 📄 License

MIT License — Libre d'utilisation

---

## 📧 Contact

- **Repository** : https://github.com/Deltek/MyEPG
- **Issues** : https://github.com/Deltek/MyEPG/issues

---

## 📝 Changelog

Voir [CHANGELOG.md](CHANGELOG.md) pour l'historique complet des versions.
