# Autoflix 🍿

> Regardez films, séries et animes en **plusieurs langues** (FR, EN, et plus) directement depuis votre terminal.

**Autoflix** est un outil en ligne de commande inspiré de `ani-cli`, pensé avant tout pour le contenu **français** (VF, VOSTFR) et tout en supportant aussi l'anglais. Il récupère les liens de différents fournisseurs pour vous permettre de streamer sans pub ni navigateur dans votre terminal.

## ✨ Fonctionnalités

- 🇫🇷 **Orientation française :** le contenu VF et VOSTFR reste la priorité.
- 🌍 Multilingue : l'anglais est aussi disponible.
- 🎬 **Grande bibliothèque :**
  - **Français (VF & VOSTFR) :** des sources fiables comme **Coflix**, **French-Stream**, **Movix**, **Anime-Sama**, **VoirAnime** et **FRAnime**.
  - **Anglais & international :** une grande variété de sources (VidSrc, etc.) donnant accès à presque n'importe quel film ou série.
- 📥 **Téléchargement d'épisodes :** un épisode ou toute une plage en `.mp4` (ffmpeg), nommés pour Jellyfin/Plex et déplacés dans votre médiathèque si vous le souhaitez.
- 🚫 **Pas de pub, pas de trackers.**
- ⚡ **Léger et rapide.**

## 🎥 Démo

https://github.com/user-attachments/assets/99759b2c-b4c1-4565-b1b8-536ba12b5f4d

> [!NOTE]
> La vidéo ci-dessus montre AutoFlix en action : choix de la langue, du fournisseur, recherche d'un titre et lancement du stream.

## 🚀 Installation

### Avec **uv** (recommandé)

```bash
uv tool install autoflix-cli
```

### Avec **pip**

```bash
pip install autoflix-cli
```

> **Note :** vous avez besoin d'un lecteur externe comme **MPV**, **VLC** ou **un navigateur**.

## 💻 Utilisation

```bash
autoflix
```

1. Choisissez votre **langue**.
2. Choisissez un **fournisseur**.
3. Recherchez un titre.
4. Sélectionnez un stream et lancez-le avec votre lecteur préféré.

> **Des drapeaux existent aussi** pour un usage non-interactif :
> `autoflix --search "titre"`, `--url`, `--extract`... Voir [docs/CLI.md](docs/CLI.md).

## 📥 Télécharger des épisodes

Nécessite **ffmpeg** dans le `PATH`. Le téléchargement passe toujours par le proxy local, qui ajoute les en-têtes exigés par les hébergeurs (sans eux, ils répondent 403).

1. **⚙ Settings** → **Choose default Player** → **download (ffmpeg)**.
2. Facultatif : **Download folder** (par défaut `~/Downloads/AutoFlix`) et **Library folder** (par exemple un partage Samba monté comme `/Volumes/medias/Series`, `off` pour désactiver).
3. Sur **Anime-Sama**, **VoirAnime** ou **FRAnime**, choisissez le premier épisode, puis le dernier dans **📥 Download up to episode** (le même pour un seul épisode).

La plage se télécharge sans aucune question :

- Pour chaque épisode, toutes les sources sont testées et la meilleure est utilisée ; en cas d'échec, la source suivante qui fonctionne est essayée.
- Un épisode en échec n'arrête pas le lot. Un récapitulatif liste à la fin les épisodes téléchargés, sautés et en échec.
- Les épisodes déjà présents dans le dossier de téléchargement ou dans la médiathèque sont sautés : une plage peut être relancée sans risque.
- `Ctrl-C` arrête le lot et supprime le fichier incomplet.
- Le téléchargement par lot ne met à jour ni l'historique ni AniList.

**Noms de fichiers.** Sur Anime-Sama, quand le titre de la saison indique sa plage (`Saga 12 Elbaf [Episode 1156 à ...]`), les fichiers suivent la numérotation absolue : `One Piece - S01E1177.mp4`. Si la saison compte plus d'épisodes que sa plage n'en annonce (récaps listés comme épisodes), les numéros seraient faux : les noms du site sont alors conservés, avec un avertissement. Sinon, quand la saison porte un numéro (`Saison 2`), les fichiers vont dans un dossier de saison : `Saison 02/Jujutsu Kaisen - S02E05.mp4` (un dossier `Season 2` existant est réutilisé). Les saisons coupées en parties (`Saison 1 Partie 2`), qui recommencent à l'épisode 1, gardent les noms du site : `<série> - <saison> - <épisode>.mp4`.

**Médiathèque.** Quand un dossier de médiathèque est défini, chaque épisode terminé est copié (sous un nom en `.part` tant que la copie n'est pas finie) dans le dossier de la série dont le nom correspond au titre, sans tenir compte de l'année ni des identifiants (`One Piece (1999) [tmdbid-37854]`), puis supprimé en local. S'il n'existe pas, l'outil propose de le créer, avec l'identifiant TMDB (`Frieren [tmdbid-209867]`, recommandé pour Jellyfin) ou sans. Si le partage n'est pas monté, si plusieurs dossiers correspondent ou si vous refusez, l'épisode reste dans le dossier de téléchargement.

**Jellyfin.** Avec **⚙ Settings** → **Jellyfin scan after downloads** (adresse du serveur et clé d'API, Tableau de bord → Clés API), une analyse des bibliothèques est lancée dès qu'un lot a ajouté au moins un épisode.

### 🔔 Suivre une saison (téléchargement automatique)

Avec le lecteur `download`, la liste des épisodes d'une saison Anime-Sama propose **🔔 Follow this season** : *cette saison uniquement*, ou *toujours la dernière saison* (la saison ou saga numérotée la plus récente : une nouvelle saga est prise dès sa sortie), puis l'épisode à partir duquel télécharger dans cette saison (pour ne pas récupérer ceux déjà vus). La version (VOSTFR, VF…) et le dossier de la série sont mémorisés. La liste se gère dans **⚙ Settings** → **🔔 Followed seasons**.

```bash
autoflix --watchlist   # saisons suivies
autoflix --sync        # télécharge les nouveaux épisodes, puis quitte
```

`--sync` ne pose aucune question : il est fait pour une tâche planifiée (cron…). Les épisodes déjà présents sont sautés, ceux qui échouent (pas encore sortis, aucune source) sont retentés au passage suivant, et Jellyfin est analysé à la fin si au moins un épisode a été ajouté. Un seul `--sync` tourne à la fois.

## 🐍 API Python

AutoFlix est aussi utilisable **comme bibliothèque** : recherchez chez les fournisseurs, résolvez le contenu et extrayez les streams directement en Python. Voir [docs/API.md](docs/API.md) pour le guide complet (en anglais).

```python
import autoflix_cli.api as af

hit = af.search("bofuri", provider="anime-sama")[0]
content = af.get(hit)
season = af.get(content.seasons[0])
stream = af.extract(season.seasons[0].episodes[0].players[0])
```

## 🛠️ Développement

```bash
# Cloner le dépôt
git clone https://github.com/PaulExplorer/autoflix-cli.git
cd autoflix-cli

# Installer en mode éditable
pip install -e .

# Ou avec uv : pour lancer
uv run autoflix
```

## 📚 Crédits

Ce projet s'appuie sur la logique et l'inspiration de plusieurs projets open source :

- [CineStream (CSX)](https://github.com/SaurabhKaperwan/CSX) par [SaurabhKaperwan](https://github.com/SaurabhKaperwan), une inspiration majeure pour l'architecture multi-fournisseurs et l'extraction des streams anglais.
- [Anime-Sama-Downloader](https://github.com/SertraFurr/Anime-Sama-Downloader) par [SertraFurr](https://github.com/SertraFurr), une implémentation de l'extraction des streams `embed4me`.
- [cloudstream-extensions-phisher](https://github.com/phisher98/cloudstream-extensions-phisher) par [phisher98](https://github.com/phisher98), une implémentation de l'extraction des streams `Veev`.
- [Anivexa-API](https://github.com/walterwhite-69/Anivexa-API) par [walterwhite-69](https://github.com/walterwhite-69) : API REST utilisée pour l'extraction des streams et sous-titres des animes en VO (anizone, anikoto, et plus).

## 📜 Licence

Ce projet est sous licence GPL-3.

## ⚠️ Avertissement

Ce message est là pour vous informer qu'**Autoflix** fonctionne strictement comme un outil de recherche automatisé et un navigateur spécialisé. Il récupère les métadonnées et les liens de fichiers vidéo sur internet, de la même manière qu'un navigateur web classique.

- **Pas d'hébergement :** Autoflix n'héberge, ne stocke ni ne distribue aucun fichier média ni contenu protégé. Tout le contenu accessible via cet outil est hébergé par des sites tiers indépendants.
- **Conformité DMCA :** ce logiciel ne viole pas les dispositions du Digital Millennium Copyright Act (DMCA), car il donne seulement accès à des liens publiquement disponibles et ne stocke aucune copie de contenu sur ses propres serveurs.
- **Responsabilité de l'utilisateur :** l'utilisation de ce logiciel et la légalité du streaming relèvent de la seule responsabilité de l'utilisateur, selon les lois de son pays ou de son état.
- **Ayants droit :** si vous pensez qu'un contenu accessible via cet outil viole votre propriété intellectuelle, merci de contacter les **hébergeurs des fichiers** ou les sites qui fournissent les streams, car les développeurs de ce dépôt n'ont aucun contrôle ni accès sur le contenu hébergé.

_Ce projet est destiné à des fins éducatives uniquement._

## 🤖 Note sur l'IA

Ce projet a été développé très rapidement avec une grosse utilisation de l'IA. L'objectif principal était que ça fonctionne, plutôt que d'avoir un code propre. Désolé d'avance pour le « code spaghetti », je voulais juste que ça marche !
