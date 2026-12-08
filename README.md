# Course Planning Tutor — Agentic AI

> **IMT Mines Alès · Département 2IA · GRP04 · Sujet 9**  
> Projet Agentic AI — Démonstration du 9 décembre 2026

**Équipe :** Kenza Mouktabil, Rihab Semmar, Chloé Desvignes et Bastien Moriconi.  
**Dépôt :** [Projet_Agent_IA](https://github.com/chloe-dvs/Projet_Agent_IA.git)

## 1. Introduction et problématique

La préparation des examens implique de concilier plusieurs matières, des échéances différentes et un temps de travail limité. Un calendrier classique permet de réserver des créneaux, mais ne tient pas nécessairement compte du contenu pédagogique, des difficultés individuelles ou des préférences de travail.

Notre projet propose un tuteur intelligent capable de construire un planning de révision personnalisé pour les étudiants de la filière 2IA. Il combine une base de connaissances académique, un agent utilisant des outils, un moteur de recherche de plannings sous contraintes et une interface de validation humaine.

L'objectif est de transformer les informations académiques et les disponibilités de l'étudiant en séances de révision concrètes, associées à des objectifs pédagogiques, sans confier au modèle de langage la responsabilité de vérifier seul la faisabilité du calendrier.

### Objectifs

- Exploiter les guides pédagogiques et syllabi de la formation.
- Identifier les notions à réviser et décomposer les matières en tâches.
- Personnaliser la planification selon les préférences et difficultés de l'étudiant.
- Respecter les indisponibilités, les horaires et les échéances connues.
- Comparer plusieurs plannings et retenir le meilleur candidat exploré.
- Permettre à l'étudiant de contrôler et d'approuver le résultat avant son enregistrement et son export.

## 2. Architecture générale

L'architecture sépare le traitement offline des données académiques de la planification interactive. Elle repose sur un agent unique, et non sur une architecture multi-agent.

![Architecture de conception](Architecture%20du%20tuteur%20de%20planification%20des%20cours.png)

Le diagramme suivant résume le flux effectivement implémenté :

```mermaid
flowchart TD
    A[Guides et syllabi PDF] --> B[P1 Extraction et validation]
    B --> C[Base académique JSON]
    C --> D[Index vectoriel ChromaDB]
    E[Étudiant — Streamlit] --> F[P2 Préférences et persona]
    F --> G[Agent ReAct — LangGraph]
    C --> G
    D --> G
    G --> H[P3 Tâches et créneaux libres]
    H --> I[Tree of Thoughts — scoring]
    I --> J[Validation des contraintes]
    J --> K{Planning valide et non vide ?}
    K -->|Non| L[Arrêt et modification]
    K -->|Oui| M{Approbation étudiante ?}
    M -->|Non| L
    M -->|Oui| N[Enregistrement et export ICS]
```

Le document [Course_Planning_Tutor_v2.pdf](Course_Planning_Tutor_v2.pdf) présente la conception initiale. Le présent README décrit l'état du code livré, qui diffère sur certains points de cette conception.

## 3. Technologies utilisées

| Technologie | Rôle |
|---|---|
| Python | Extraction, logique métier et planification |
| Pydantic | Modélisation et validation des objets |
| pdfplumber / pypdf | Lecture et extraction des documents PDF |
| ReportLab | Production de synthèses PDF |
| Sentence Transformers — multilingual-e5-small | Embeddings sémantiques multilingues |
| ChromaDB | Stockage et recherche vectorielle persistante |
| Ollama — Qwen2.5:3b par défaut | Modèle de langage local, extraction de préférences et décomposition pédagogique |
| LangChain | Prompts, messages, communication avec le LLM et outils |
| LangGraph | Orchestration et interruption pour approbation humaine |
| icalendar / recurring-ical-events | Traitement de calendriers et d'événements récurrents |
| Streamlit | Interface utilisateur |
| pytest | Tests automatisés |

## 4. P1 — Construction de la base de connaissances

### 4.1 Sources et périmètre

Les données académiques proviennent des documents pédagogiques collectés pour la filière 2IA : guides pédagogiques et syllabi des semestres S8, S9 et S10, notamment des parcours IAIL et IASD. Les fichiers sont organisés dans `data/2IA/`.

Le dépôt contient les statistiques suivantes, relevées directement dans les fichiers livrés :

| Indicateur | Valeur |
|---|---:|
| Fichiers PDF sources (dont une copie présente dans deux dossiers) | 18 |
| Modules dans academic_data.json | 17 |
| Matières distinctes | 44 |
| Passages présents dans la base vectorielle | 261 |
| Examens enregistrés dans le JSON livré | 0 |
| Événements d'emploi du temps enregistrés | 0 |

Les dates d'examen peuvent être complétées dans l'interface. L'absence d'emploi du temps académique signifie que le système ne peut exclure automatiquement les cours qui ne lui ont pas été fournis.

### 4.2 Extraction et structuration

Le module `src/ingestion/document_parser.py` distingue les guides pédagogiques des syllabi et utilise des méthodes d'extraction adaptées à leur mise en page :

1. Parcours récursif des PDF et exclusion des fichiers de synthèse.
2. Détection du type de document.
3. Extraction du texte et des tableaux à partir de leur structure spatiale.
4. Identification des rubriques pédagogiques et normalisation des champs.
5. Conversion en objets Pydantic.

En présence de texte illisible, une tentative d'OCR peut être effectuée avec OCRmyPDF, Tesseract (français) et Ghostscript. Les copies OCR sont mises en cache. Les erreurs individuelles sont journalisées et les documents non extractibles sont ignorés par l'agrégateur.

Les modules sont regroupés selon la paire (identifiant, nom). Les matières doivent disposer d'identifiants uniques dans la base commune. Les informations structurées comprennent, lorsqu'elles sont disponibles, les identifiants, intitulés, ECTS, coefficients, résumés, prérequis, modalités d'évaluation, méthodes pédagogiques, contenus et objectifs d'apprentissage.

### 4.3 Validation

Le pipeline `src/ingestion/pipeline.py` réalise l'extraction puis contrôle les données avec `src/ingestion/validation.py` :

- présence des champs obligatoires ;
- cohérence des identifiants et références ;
- doublons et valeurs académiques incohérentes ;
- cohérence des dates, lorsque celles-ci existent.

Les anomalies sont distinguées en erreurs et avertissements. Une erreur bloquante empêche l'écriture de la base validée ; les avertissements sont journalisés. Le résultat est enregistré dans `output/academic_data.json`.

### 4.4 Retrieval-Augmented Generation (RAG)

Le RAG apporte au modèle de langage du contexte académique spécifique aux matières sélectionnées, afin de limiter les réponses génériques et les inventions.

La phase d'indexation (`src/rag/ingestion.py`) :

- découpe séparément les rubriques pédagogiques en passages de 280 tokens au maximum, avec un chevauchement de 40 tokens ;
- ajoute un en-tête contextualisant chaque passage (module, matière, rubrique) ;
- associe des métadonnées permettant le filtrage ;
- calcule des embeddings normalisés avec `intfloat/multilingual-e5-small`, en utilisant le préfixe `passage:` ;
- stocke les vecteurs dans la collection persistante `academic_e5_v1` de ChromaDB, avec une distance cosinus.

Lors de la recherche (`src/rag/retriever.py`), la requête est encodée avec le même modèle et le préfixe `query:`. Les résultats sont classés par proximité sémantique, avec un score égal à 1 moins la distance cosinus. Le retriever accepte des filtres par matière, module, programme et rubrique.

L'agent récupère jusqu'à cinq passages par matière sélectionnée. Si l'index est indisponible ou ne retourne aucun résultat, il conserve le contexte issu du JSON académique (nom, résumé, prérequis et évaluation). Cette stratégie de repli rend la planification moins dépendante du moteur vectoriel.

Les informations exactes, notamment les dates, restent issues de données structurées et non de la similarité sémantique.

## 5. P2 — Profil étudiant et personnalisation

### 5.1 Préférences

L'étudiant renseigne ses matières, ses difficultés, sa période de révision, sa durée de séance préférée (30, 60, 90 ou 120 minutes), ses horaires autorisés, sa charge quotidienne maximale, ses jours indisponibles et sa préférence concernant les week-ends.

Il peut également fournir des contraintes en langage naturel. Le LLM les convertit en informations structurées, ensuite contrôlées par Python. En présence d'une ambiguïté, une clarification est demandée plutôt que d'appliquer silencieusement une contrainte incertaine.

### 5.2 Personas

Cinq profils types permettent d'adapter les critères de choix du planning.

| Persona | Urgence | Difficulté | Régularité | Équilibre | Flexibilité |
|---|---:|---:|---:|---:|---:|
| Balanced | 0,20 | 0,20 | 0,15 | 0,35 | 0,10 |
| Deadline-Driven | 0,50 | 0,20 | 0,10 | 0,10 | 0,10 |
| Improvement-Focused | 0,20 | 0,50 | 0,10 | 0,10 | 0,10 |
| Structured | 0,20 | 0,15 | 0,40 | 0,15 | 0,10 |
| Flexible | 0,20 | 0,15 | 0,10 | 0,15 | 0,40 |

Le matching est déterministe : les réponses au questionnaire (de 1 à 5), la priorité explicite, le style d'organisation et des indices secondaires sont convertis en points par critère. Le score de chaque persona est calculé par produit scalaire entre ces points et ses pondérations. Le persona ayant le score maximal est retenu.

Ces poids sont des choix heuristiques de conception, non des paramètres appris ni des valeurs validées scientifiquement.

## 6. P3 — Agent et moteur de planification

### 6.1 Agent ReAct et utilisation d'outils

L'agent (`src/agents/planning_agent.py`) utilise ChatOllama avec des outils LangChain. Sa boucle est bornée à six itérations et impose la récupération du contexte avant la génération du planning.

| Outil | Entrée | Sortie |
|---|---|---|
| retrieve_academic_context | Profil et base accessibles dans le contexte de l'agent | Contextes académiques par matière (JSON) |
| generate_study_schedule | Contextes récupérés | Résumé du planning : validité, séances, score et tâches restantes |

Les deux outils sont exposés au LLM. D'autres fonctions Python réalisent les sous-étapes de calcul : calendrier, décomposition, génération de candidats, validation et export. Le LLM ne peut ni enregistrer ni approuver directement le résultat.

### 6.2 Calcul des créneaux

Le moteur fusionne les périodes occupées provenant des examens, de l'emploi du temps disponible, du calendrier personnel lorsqu'un chemin ICS est fourni et des indisponibilités déclarées. Il calcule ensuite les intervalles libres compatibles avec les préférences. Les dates sont normalisées dans le fuseau Europe/Paris.

Le support ICS personnel existe dans la logique métier, mais aucun champ de téléversement ICS personnel n'est exposé dans l'interface principale actuelle.

### 6.3 Décomposition pédagogique

À partir des matières sélectionnées et des contextes RAG, le modèle propose des tâches de révision décrites par des objectifs pédagogiques, une durée estimée et une importance. Les tâches trop longues sont subdivisées selon la durée de séance souhaitée.

La priorité d'une tâche est calculée par la combinaison suivante :

```text
Priorité = 0,4 × importance + 0,3 × difficulté + 0,3 × urgence
```

La difficulté dépend de la sélection de l'étudiant et l'urgence du délai avant l'examen connu. Une décomposition de repli basée sur les informations structurées est disponible en cas d'échec de la génération LLM.

### 6.4 Tree of Thoughts (ToT)

Le module `src/planning/tree_of_thoughts.py` implémente une exploration heuristique de type beam search, inspirée de Tree of Thoughts. Au lieu de générer un planning unique, il explore plusieurs façons d'ordonner et de placer les tâches :

- **deadline_first** : échéances les plus proches en priorité ;
- **weakness_first** : matières difficiles en priorité ;
- **balanced** : alternance entre les matières.

Un nœud représente une solution partielle. Les placements incompatibles avec les contraintes sont écartés et les meilleurs candidats sont conservés selon leur score. L'exploration est bornée par défaut à une largeur de faisceau de 3, une profondeur maximale de 30, une limite de 5 secondes pour la recherche et 3 placements candidats par tâche. La limite de recherche ne correspond pas à la durée totale de génération, qui inclut également les appels LLM et RAG.

Le résultat est le meilleur planning parmi les candidats explorés, sans garantie d'optimalité globale.

### 6.5 Contraintes strictes

Le moteur Python vérifie :

- l'absence de chevauchement entre séances et événements occupés ;
- le respect des plages horaires autorisées ;
- l'autorisation ou non des révisions le week-end ;
- la présence des séances avant les examens connus ;
- le respect du nombre maximal d'heures quotidiennes.

Les tâches qui ne peuvent pas être intégrées sont explicitement signalées. Un planning peut donc être réalisable mais incomplet.

### 6.6 Fonction de scoring multicritère

Les cinq critères souples sont normalisés entre 0 et 1 :

| Critère | Interprétation |
|---|---|
| Urgence U | Récompense la planification suffisamment tôt avant les examens |
| Difficulté D | Favorise le temps consacré aux matières difficiles |
| Régularité R | Valorise la durée préférée des séances et une charge journalière régulière |
| Équilibre B | Mesure l'homogénéité de répartition entre les matières sélectionnées |
| Flexibilité F | Valorise la marge de disponibilité conservée |

On calcule également la couverture C, égale au rapport entre les minutes planifiées et les minutes requises, plafonné à 1.

```text
Q = wU × U + wD × D + wR × R + wB × B + wF × F
S = C × (0,35 + 0,65 × Q)
```

Les poids proviennent du persona et leur somme vaut 1. La couverture pénalise les solutions qui laissent trop de tâches non planifiées. Le score mesure la qualité relative du planning selon les préférences, et non le niveau de maîtrise de l'étudiant.

## 7. P4 — Orchestration, validation humaine et export

LangGraph pilote les étapes suivantes :

1. **generate** : exécution de l'agent et du moteur de planification.
2. **review** : interruption du graphe si le planning est valide et non vide.
3. **save** : reprise uniquement après approbation explicite de l'étudiant.

```mermaid
flowchart TD
    A[START] --> B[generate]
    B --> C{Résultat valide ?}
    C -->|Non| E[END]
    C -->|Oui| D[review — interrupt]
    D -->|Refus ou modification| E
    D -->|Approbation| F[save]
    F --> E
```

Le checkpoint en mémoire conserve l'état du graphe durant l'interaction. Un refus permet de modifier les préférences et de relancer la génération. Un planning approuvé est sauvegardé avec le profil étudiant, au format JSON et ICS, dans `data/students/<student_id>/`.

L'interface Streamlit présente les séances sous forme de calendrier hebdomadaire, liste et répartition par matière. Elle affiche le score, les tâches non planifiées et les détails de validation. L'utilisateur peut télécharger le calendrier ICS après approbation.

### Mémoire et adaptation

Le module `student_memory.py` fournit une mémoire locale séparée pour chaque identifiant étudiant, avec des fonctions de sauvegarde du profil et de mise à jour des retours sur les séances. Le moteur sait conserver les séances terminées lors d'une replanification si un planning précédent lui est transmis. Toutefois, le suivi de progression et la replanification fondée sur cette mémoire ne sont pas encore raccordés au parcours Streamlit principal.

## 8. Patterns agentiques

| Pattern | Application dans le projet |
|---|---|
| Tool Use | L'agent appelle les outils de récupération académique et de génération. |
| Planning | Décomposition des objectifs et exploration de solutions par ToT. |
| Human-in-the-loop | L'étudiant approuve ou refuse le planning avant enregistrement. |
| Reflection | Contrôle algorithmique des candidats ; pas de boucle autonome de critique LLM explicitement implémentée. |
| Multi-Agent | Non utilisé : le projet repose sur un agent unique. |

## 9. Organisation du dépôt

```text
Projet_Agent_IA/
├── app.py                      # Interface Streamlit
├── requirements.txt
├── .env.example
├── data/
│   └── 2IA/                    # Guides et syllabi sources
├── output/
│   ├── academic_data.json     # Base structurée
│   └── chroma_db/              # Index vectoriel persistant
├── src/
│   ├── schemas.py              # Modèles de données
│   ├── config.py               # Configuration Ollama
│   ├── ingestion/              # Parsing, extraction, validation
│   ├── rag/                    # Indexation et recherche
│   ├── personas/               # Profils et matching
│   ├── planning/               # Tâches, ToT, contraintes, scoring
│   ├── agents/                 # Agent et outils exposés
│   ├── tools/                  # Préférences, calendrier, export
│   ├── graphs/                 # État et orchestration LangGraph
│   └── memory/                 # Mémoire étudiante
├── tests/                      # Tests automatisés
├── evaluation/                 # Scénarios à compléter
└── docs/                       # Documentation complémentaire
```

## 10. Installation et exécution

### Prérequis

Python 3.10 ou supérieur (3.11 recommandé), Ollama installé, accès aux modèles lors de leur premier téléchargement.

Depuis la racine du dépôt :

```bash
python -m venv .venv
```

Activation sous Windows PowerShell :

```powershell
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

Sous Linux/macOS :

```bash
source .venv/bin/activate
cp .env.example .env
```

Installer les dépendances et préparer le modèle :

```bash
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
```

Démarrer Ollama si le service n'est pas déjà actif (`ollama serve`, dans un terminal séparé).

La configuration prévoit notamment :

```dotenv
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:3b
```

La variable EMBEDDING_MODEL de .env.example correspond à une configuration historique : le RAG actuel utilise directement multilingual-e5-small dans son code. Il n'est donc pas nécessaire de télécharger nomic-embed-text pour ce pipeline.

Pour reconstruire la base académique et l'index :

```bash
python -m src.ingestion.pipeline
python -m src.rag.ingestion
```

Attention : cette reconstruction remplace le JSON existant par les données extraites des PDF ; conserver une copie des éventuels examens et horaires ajoutés séparément. Pour les PDF nécessitant l'OCR, installer également OCRmyPDF et ses dépendances système.

Lancer ensuite l'application :

```bash
streamlit run app.py
```

Le JSON et l'index sont déjà présents dans l'archive livrée ; la reconstruction est donc facultative pour une première démonstration. Le modèle E5 doit néanmoins être accessible localement ou téléchargeable.

## 11. Tests et évaluation

Les tests implémentés couvrent principalement :

| Domaine | Vérifications |
|---|---|
| Calendrier | Récurrence ICS, fusion des indisponibilités, créneaux et week-ends |
| Préférences | Validation, extraction, ambiguïtés et échecs LLM |
| Personas | Validité des poids, attribution et déterminisme |
| Planification | Charge quotidienne, échéances, manque de temps, découpage et conservation des séances terminées |
| Scoring | Bornes du score, couverture, urgence, difficulté, régularité et équilibre |
| Mémoire | Isolation des profils et mise à jour de progression |

Commande :

```bash
python -m pytest -q
```

Les fichiers de tests dédiés à l'ingestion, au RAG, au workflow complet et à l'export sont encore des squelettes. Les scénarios d'évaluation sont également à compléter. Aucun taux de réussite de tests ni résultat utilisateur n'est revendiqué ici : l'environnement d'inspection ne disposait pas de pytest et l'application n'a pas été exécutée de bout en bout.

### Indicateurs de réussite proposés dans le Project Canvas

| Indicateur | Cible initiale | Méthode envisagée |
|---|---:|---|
| Objectifs de révision atteints | ≥ 80 % | Objectifs achevés / objectifs planifiés |
| Satisfaction utilisateur | ≥ 4/5 | Questionnaire après utilisation |
| Amélioration des scores aux quiz | ≥ 10 % | Comparaison avant/après révision |

Ces valeurs sont des objectifs et non des résultats expérimentaux. Le score interne du planning ne doit pas être confondu avec ces mesures d'efficacité pédagogique.

## 12. Scénario de démonstration

1. Sélectionner plusieurs matières et déclarer une matière difficile, une échéance d'examen et des disponibilités.
2. Générer le planning ; observer le persona attribué, les séances et objectifs, les tâches non planifiées et les traces des outils.
3. Vérifier les contraintes, approuver le planning puis télécharger le fichier ICS et l'importer dans un agenda compatible.

Un deuxième scénario peut imposer un temps insuffisant afin de vérifier que le moteur signale les tâches restantes au lieu de surcharger le calendrier.

## 13. Limites et perspectives

| Limite | Amélioration envisagée |
|---|---|
| Corpus incomplet et formats PDF variables | Étendre la collecte, améliorer l'OCR et tester la fidélité de l'extraction |
| Absence d'examens et d'EDT dans la base livrée | Intégrer les calendriers académiques structurés |
| Variabilité des réponses du LLM local | Renforcer les sorties structurées et comparer des modèles capables d'utiliser des outils |
| Recherche ToT bornée | Étudier le compromis entre temps de calcul, couverture et qualité |
| Personas heuristiques | Calibrer les pondérations à partir de retours étudiants |
| Suivi de progression non intégré à l'interface | Connecter la mémoire et proposer une replanification incrémentale |
| Import ICS personnel non exposé dans l'UI | Ajouter un téléversement et sa validation |
| Évaluation expérimentale incomplète | Compléter les tests et mener une étude utilisateur |

### Protection des données

Les données académiques communes et les profils individuels sont séparés. L'utilisation d'Ollama local limite le transfert de contexte à un service distant lorsque le serveur est effectivement local. Les profils et plannings sont enregistrés sur le disque.

Le prototype ne met toutefois pas en place d'authentification ni de contrôle d'accès multi-utilisateur complet. Il est destiné à un usage de démonstration ou local ; un déploiement partagé nécessiterait une sécurisation des données personnelles et une vérification des droits de diffusion des documents pédagogiques.

## 14. Conclusion

Course Planning Tutor illustre l'intérêt d'une architecture hybride combinant IA générative, recherche documentaire et méthodes algorithmiques déterministes. Le RAG enrichit la compréhension du contenu des matières ; le LLM transforme ce contenu en objectifs de révision ; le moteur ToT explore des solutions sous contraintes, tandis que LangGraph garantit une intervention humaine avant l'enregistrement.

L'apport principal du projet est de ne pas réduire la planification à la génération de texte par un LLM : il produit un calendrier structuré, personnalisable, vérifiable et exportable. Le prototype constitue une base fonctionnelle de planification, dont l'efficacité pédagogique réelle devra être confirmée par des tests complémentaires et des retours d'étudiants.
