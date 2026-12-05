# Epickathons Agent

Prototype d'agent IA qui recense **les hackathons organisés en France**, vérifie leurs informations
sur les sites officiels et estime le **coût d'un déplacement depuis Epitech Nice**.
Il tourne seul chaque semaine et envoie un résumé sur Telegram et par mail.

**Page web : [epickathons.vercel.app](https://epickathons.vercel.app)** (protégée par mot de passe,
identifiant au choix).

> Projet réalisé dans le cadre d'une mission confiée par Epitech Nice : trouver les hackathons
> auxquels les étudiants peuvent participer, avec une prise en charge du transport et de l'hôtel.

---

## Ce que fait l'agent

Chaque lundi à 8 h, une seule commande enchaîne six étapes :

| # | Étape | Comment |
|---|---|---|
| 1 | **Recherche web** | 33 recherches (15 villes, 12 thèmes, 6 mois à venir) avec l'outil de recherche de Claude |
| 2 | **Lecture des pages** | Téléchargement des pages trouvées, extraction des hackathons par Claude, suivi des agendas (pages suivantes, rubriques) |
| 3 | **Scrapers** | Lecture directe de Devpost, MLH, Eventbrite et Luma |
| 4 | **Doublons** | Fusion automatique des doublons évidents ; les autres sont signalés pour relecture |
| 5 | **Vérification** | Recherche de la page de l'organisateur : dates, lieu, tarif et conditions d'accès |
| 6 | **Export et résumé** | Fichier JSON pour la future page web, résumé sur Telegram et par mail |

### Ce qui rend la liste fiable

- **Preuve obligatoire.** Pour qu'une fiche soit « vérifiée », Claude doit citer mot pour mot
  la phrase de la page officielle qui donne la date ; le code contrôle que cette phrase existe vraiment.
  Les agrégateurs (sites qui recopient des événements) ne comptent jamais comme preuve.
- **Le code contrôle ce que dit l'IA.** Dates passées, pays étranger, liens inventés : tout est filtré
  par le programme, pas laissé au jugement du modèle.
- **Conditions d'accès.** Chaque fiche indique : ouvert à tous, étudiants, master/doctorat seulement,
  professionnels, ou non précisé. Les hackathons **réservés à une autre école sont masqués**
  (jamais supprimés), seulement si une phrase de la page le prouve.
- **Hackathons en ligne.** Gardés seulement si une phrase de la page prouve que l'organisateur
  est en France ; sinon ils sont masqués automatiquement (et réaffichés si la preuve apparaît).
- **Fiches sans page officielle.** Après 2 recherches infructueuses, une nouvelle tentative
  toutes les 4 semaines seulement, pour ne pas payer chaque semaine la même recherche.
- **Respect des sites.** `robots.txt` respecté, 2 secondes entre deux requêtes sur un même site,
  aucun contournement des refus (403) ; LinkedIn, Facebook, X, etc. exclus.

### Estimation du coût depuis Nice (par personne, hors repas)

- moins de 60 km (Sophia Antipolis…) : bus ou TER, pas d'hôtel ;
- moins de 5 h de train (Marseille, Lyon, Montpellier…) : train ;
- 5 h de train ou plus (Paris, Lille, Strasbourg…) : avion, avec le prix du train affiché à côté ;
- hôtel : une nuit par nuit d'événement, plus la veille si le trajet dépasse 2 h
  (140 € à Paris, 120 € dans les grandes villes, 90 € ailleurs).

**Ce sont des ordres de grandeur, pas des prix de billets.** Les tarifs ont été relevés le 02/12/2026
sur des comparateurs et varient du simple au double selon la date de réservation.
Tous les paramètres se règlent dans `.env`.

---

## Page web

**[https://epickathons.vercel.app](https://epickathons.vercel.app)** — protégée par mot de passe (identifiant au choix).

- Liste des hackathons à venir groupée par mois, panneau « Prochains départs depuis Nice ».
- Filtres : recherche, accès, sur place / en ligne, coût maximum, vérifiés seulement.
- Bandeau de mise à jour (orange si la collecte a échoué ou date de plus de 8 jours).
- Téléchargement du rapport PDF de l'agent et impression de la sélection filtrée.

Fonctionnement :

- Le site (dossier `web/`, HTML/CSS/JS sans framework) est hébergé sur Vercel, offre gratuite,
  dossier racine `hackathon-finder/web`.
- `web/middleware.js` demande le mot de passe pour **tout** le site, données et PDF compris.
  Le mot de passe est la variable `SITE_PASSWORD` définie dans Vercel, jamais dans le dépôt ;
  sans elle, le site reste fermé.
- Après chaque collecte, l'agent copie `hackathons.json` et le rapport PDF dans `web/data/`,
  committe **uniquement ces deux fichiers** et les pousse sur GitHub (`GITHUB_TOKEN`, clé limitée
  à ce dépôt) ; Vercel redéploie alors la page tout seul. `PUBLISH=0` dans `.env` désactive ce push.

## Installation

Prérequis : Ubuntu, Python 3.11 ou plus, une clé API Claude.

```bash
sudo apt install python3-venv          # une seule fois
git clone git@github.com:GA2207/Epickathons_Agent.git
cd Epickathons_Agent/hackathon-finder
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env                   # puis remplir les clés (voir ci-dessous)
.venv/bin/pytest                       # 53 tests
```

### Configuration (`.env`)

| Variable | Rôle |
|---|---|
| `ANTHROPIC_API_KEY` | Clé API Claude (console Claude, rubrique Clés) |
| `CLAUDE_MODEL` | Modèle utilisé, `claude-haiku-5-5` par défaut |
| `WEEKLY_BUDGET_USD` | Plafond de dépense par collecte (2 $ par défaut) |
| `NOTIFY_CHANNELS` | `telegram`, `mail`, `telegram,mail`, ou vide |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Bot créé avec @BotFather |
| `MAIL_SMTP_HOST`, `MAIL_USER`, `MAIL_PASSWORD`, `MAIL_TO` | Envoi par SMTP (Gmail : mot de passe d'application) |
| `STUDENTS`, `HOTEL_*`, `PLANE_FROM_TRAIN_HOURS`… | Paramètres de l'estimation des coûts |

`.env` contient des secrets : il ne doit jamais être partagé ni envoyé sur un dépôt.

### Collecte automatique (minuteur systemd)

Les fichiers `~/.config/systemd/user/epickathons.service` et `epickathons.timer` lancent la collecte
chaque lundi à 8 h. Si le PC est éteint à ce moment-là, elle part à la prochaine ouverture de session.

```bash
systemctl --user enable --now epickathons.timer   # activer
systemctl --user list-timers epickathons.timer    # prochaine exécution
systemctl --user disable --now epickathons.timer  # désactiver
```

---

## Commandes

| Commande | Rôle |
|---|---|
| `systemctl --user start epickathons.service` | Lancer une collecte complète maintenant (environ 1 h 30) |
| `tail -f data/logs/weekly.log` | Suivre une collecte en cours |
| `.venv/bin/python -m hackathon_finder.travel` | Liste des hackathons visibles avec le coût depuis Nice |
| `.venv/bin/python -m hackathon_finder.export` | Régénérer `data/export/hackathons.json` |
| `.venv/bin/python -m hackathon_finder.notify "texte"` | Envoyer un message de test |
| `.venv/bin/python -m hackathon_finder.dedup` puis `--apply` | Proposer puis appliquer une fusion de doublons après relecture |
| `.venv/bin/python -m hackathon_finder.verify --ids 12,34` | Revérifier des fiches précises |

---

## Coûts

| Poste | Ordre de grandeur |
|---|---|
| Collecte hebdomadaire complète | 0,30 à 0,90 $ (moins quand les pages n'ont pas changé) |
| Modèle | Claude Haiku 5.5 : 0,10 $ / 0,50 $ par million de tokens (entrée / sortie) |
| Recherche web | 10 $ pour 1 000 recherches |

Pris sur les crédits API mensuels inclus dans l'abonnement Claude Max.

---

## Organisation du code

```
hackathon_finder/
├── weekly.py     collecte hebdomadaire complète (orchestration, résumé, alerte)
├── agent.py      recherche web, lecture des pages, extraction par Claude
├── sources/      scrapers Devpost, MLH, Eventbrite, Luma
├── dedup.py      détection et fusion des doublons
├── verify.py     vérification sur les sites officiels, conditions d'accès
├── travel.py     estimation du coût depuis Nice
├── export.py     export JSON pour la page web
├── report.py     rapport PDF joint au résumé et téléchargeable sur la page
├── publish.py    publication des données de la page sur GitHub
├── notify.py     notifications Telegram et mail
├── db.py         base SQLite (fiches, alias de doublons, cache des pages, historique)
├── models.py     modèle d'un hackathon
├── france.py     reconnaissance d'un lieu français et d'un vrai hackathon
└── config.py     lecture de .env
web/              page web (Vercel) : index.html, style.css, app.js, middleware.js, data/
data/
├── hackathons.db         base de données
├── backup-*.db           sauvegardes automatiques avant chaque fusion
├── export/hackathons.json
└── logs/weekly.log
```

---

## Limites connues (prototype)

- **Couverture incomplète.** Les sites qui refusent les robots ou ne répondent pas (environ 16 pages
  par collecte) sont ignorés ; un hackathon annoncé seulement sur LinkedIn ou Instagram n'est pas trouvé.
- **Conditions d'accès.** Le code prouve que la phrase citée existe, pas que Claude l'a bien comprise :
  à relire avant de s'inscrire. Environ 4 fiches sur 10 ne précisent pas qui peut participer.
- **Coûts approximatifs**, voir plus haut.
- **Doublons renommés.** Un même événement peut revenir sous un nouveau nom ; il est alors signalé
  dans le résumé, pas fusionné automatiquement.
- **Dépend du PC** : il doit être allumé le lundi (la session n'a pas besoin d'être ouverte grâce à
  `loginctl enable-linger` ; s'il est éteint, la collecte part au démarrage suivant).

## Prochaines étapes

- Plafond Epitech par nuit d'hôtel et nombre d'étudiants par déplacement, pour des coûts plus justes.
