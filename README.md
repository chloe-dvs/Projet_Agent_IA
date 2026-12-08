# Course Planning Tutor — Agentic AI

> **IMT Mines Alès · Département 2IA · GRP04 · Sujet 9**  
> Projet Agentic AI — Démonstration du 9 décembre 2026

**Équipe et répartition des responsabilités :**

| Partie | Responsable | Contribution |
|---|---|---|
| P1 | Rihab SEMMAR | Base de connaissances, extraction, validation et RAG |
| P2 | Bastien MORICONI | Préférences, personas et mémoire étudiante |
| P3 | Chloé DESVIGNES | Décomposition pédagogique, créneaux, ToT, contraintes et scoring |
| P4 | Kenza MOUKTABIL | Agent IA, Tool Calling, orchestration LangGraph, intégration, interface, HITL, export et tests end-to-end |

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

Le schéma de conception initial est disponible dans [ce fichier](Architecture%20du%20tuteur%20de%20planification%20des%20cours.png). Le diagramme suivant résume le flux effectivement implémenté : l'agent appelle deux outils, dont le second exécute le pipeline de planification de P3.

```mermaid
flowchart TD
    A[Guides et syllabi PDF] --> B[P1 Extraction et validation]
    B --> C[Base académique]
    C --> D[Index vectoriel ChromaDB]
    E[Étudiant — Streamlit] --> F[P2 Préférences et persona]
    F --> G[P4 Agent ReAct — LangGraph]
    C --> G
    G --> R[Outil retrieve_academic_context]
    D --> R
    R --> S[Outil generate_study_schedule]
    S --> H[P3 Tâches et créneaux libres]
    H --> I[Tree of Thoughts — scoring]
    I --> J[Validation des contraintes]
    J --> K{Planning valide et non vide ?}
    K -->|Non| L[Arrêt et modification]
    K -->|Oui| M{Approbation étudiante ?}
    M -->|Modifier| L
    M -->|Refuser| O[Fin sans sauvegarde]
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
| Ollama — Mistral (`mistral:latest`) par défaut | Modèle de langage local, Tool Calling, extraction de préférences et décomposition pédagogique |
| LangChain | Prompts, messages, communication avec le LLM et outils |
| LangGraph | Orchestration et interruption pour approbation humaine |
| icalendar / recurring-ical-events | Traitement de calendriers et d'événements récurrents |
| Streamlit | Interface utilisateur |
| pytest | Tests automatisés |

## 4. P1 — Construction de la base de connaissances (Rihab SEMMAR)

### 4.1 Sources et périmètre

Les données académiques proviennent des documents pédagogiques collectés pour la filière 2IA : guides pédagogiques et syllabi des semestres S8, S9 et S10, notamment des parcours IAIL et IASD. Les fichiers sont organisés dans `data/2IA/`.

Le dépôt contient les statistiques suivantes, relevées directement dans les fichiers livrés :

| Indicateur | Valeur |
|---|---:|
| Fichiers PDF sources (dont une copie présente dans deux dossiers) | 18 |
| Modules (base académique) | 17 |
| Matières distinctes | 44 |
| Passages présents dans la base vectorielle | 261 |
| Examens disponibles dans la base académique | 0 |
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

Les anomalies sont distinguées en erreurs et avertissements. Une erreur bloquante empêche l'écriture de la base validée ; les avertissements sont journalisés. Le pipeline offline produit `output/academic_data.json` pour l’indexation. Dans la version livrée, `src/rag/academic_loader.py` reconstruit les objets `AcademicData` directement depuis les documents et métadonnées de ChromaDB, sans calculer d’embeddings. Le JSON intermédiaire n’est pas inclus dans la dernière archive : la base de connaissances utilisée par l'application est ChromaDB uniquement.

### 4.4 Retrieval-Augmented Generation (RAG)

Le RAG apporte au modèle de langage du contexte académique spécifique aux matières sélectionnées, afin de limiter les réponses génériques et les inventions.

La phase d'indexation (`src/rag/ingestion.py`) :

- découpe séparément les rubriques pédagogiques en passages de 280 tokens au maximum, avec un chevauchement de 40 tokens ;
- ajoute un en-tête contextualisant chaque passage (module, matière, rubrique) ;
- associe des métadonnées permettant le filtrage ;
- calcule des embeddings normalisés avec `intfloat/multilingual-e5-small`, en utilisant le préfixe `passage:` ;
- stocke les vecteurs dans la collection persistante `academic_e5_v1` de ChromaDB, avec une distance cosinus.

Lors de la recherche (`src/rag/retriever.py`), la requête est encodée avec le même modèle et le préfixe `query:`. Les résultats sont classés par proximité sémantique, avec un score égal à 1 moins la distance cosinus. Le retriever accepte des filtres par matière, module, programme et rubrique.

L'agent récupère jusqu'à cinq passages par matière sélectionnée. Si l'index est indisponible ou ne retourne aucun résultat, il conserve le contexte structuré déjà chargé en mémoire (nom, résumé, prérequis et évaluation). Ce repli concerne la recherche après chargement de la base académique ; l’index reste nécessaire au démarrage de cette version.

Les informations exactes, notamment les dates, restent issues de données structurées et non de la similarité sémantique.

## 5. P2 — Profil étudiant et personnalisation (Bastien MORICONI)

### 5.1 Préférences

L'étudiant renseigne ses matières, ses difficultés, sa période de révision, sa durée de séance préférée (30, 60, 90 ou 120 minutes), ses horaires autorisés, sa charge quotidienne maximale, ses indisponibilités ponctuelles ou récurrentes et sa préférence de mélange des matières. La priorité et le style sont déduits du questionnaire d’habitudes. Le moteur conserve une contrainte week-end, mais le formulaire actuel ne propose pas de choix explicite pour celle-ci.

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

## 6. P3 — Moteur intelligent de planification (Chloé DESVIGNES)

### 6.1 Calcul des créneaux

Le moteur fusionne les périodes occupées provenant des examens, de l'emploi du temps disponible, du calendrier personnel lorsqu'un chemin ICS est fourni et des indisponibilités déclarées. Il calcule ensuite les intervalles libres compatibles avec les préférences. Les dates sont normalisées dans le fuseau Europe/Paris.

Le formulaire permet désormais de téléverser un calendrier ICS académique, personnel ou combiné. Les événements occupés sont pris en compte dans le calcul des créneaux et affichés dans le calendrier de résultats.

### 6.2 Décomposition pédagogique

À partir des matières sélectionnées et des contextes RAG, le modèle propose des tâches de révision décrites par des objectifs pédagogiques, une durée estimée et une importance. Les tâches trop longues sont subdivisées selon la durée de séance souhaitée.

La priorité d'une tâche est calculée par la combinaison suivante :

```text
Priorité = 0,4 × importance + 0,3 × difficulté + 0,3 × urgence
```

La difficulté dépend de la sélection de l'étudiant et l'urgence du délai avant l'examen connu. Une décomposition de repli basée sur les informations structurées est disponible en cas d'échec de la génération LLM.

### 6.3 Tree of Thoughts (ToT)

Le module `src/planning/tree_of_thoughts.py` implémente une exploration heuristique de type beam search, inspirée de Tree of Thoughts. Au lieu de générer un planning unique, il explore plusieurs façons d'ordonner et de placer les tâches :

- **deadline_first** : échéances les plus proches en priorité ;
- **weakness_first** : matières difficiles en priorité ;
- **balanced** : alternance entre les matières.

Un nœud représente une solution partielle. Les placements incompatibles avec les contraintes sont écartés et les meilleurs candidats sont conservés selon leur score. L'exploration est bornée par défaut à une largeur de faisceau de 3, une profondeur maximale de 30, une limite de 5 secondes pour la recherche et 3 placements candidats par tâche. La limite de recherche ne correspond pas à la durée totale de génération, qui inclut également les appels LLM et RAG.

Le résultat est le meilleur planning parmi les candidats explorés, sans garantie d'optimalité globale.

### 6.4 Contraintes strictes

Le moteur Python vérifie :

- l'absence de chevauchement entre séances et événements occupés ;
- le respect des plages horaires autorisées ;
- l'autorisation ou non des révisions le week-end ;
- la présence des séances avant les examens connus ;
- le respect du nombre maximal d'heures quotidiennes.

Les tâches qui ne peuvent pas être intégrées sont explicitement signalées. Un planning peut donc être réalisable mais incomplet.

### 6.5 Fonction de scoring multicritère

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

## 7. P4 — Agent, orchestration et intégration (Kenza MOUKTABIL)

P4 assure l'intégration end-to-end des composants P1, P2 et P3 dans une application agentique unique. Cette contribution couvre la création de l'agent, ses outils, le workflow LangGraph, la validation humaine, l'interface et l'export.

### 7.1 Agent ReAct et utilisation d'outils

L'agent (`src/agents/planning_agent.py`) utilise ChatOllama avec des outils LangChain. Sa boucle est bornée à six itérations et impose la récupération du contexte avant la génération du planning : le LLM appelle lui-même les deux outils, et la boucle garantit l'ordre (récupération, puis génération).

| Outil | Entrée | Sortie |
|---|---|---|
| retrieve_academic_context | Profil et base accessibles dans le contexte de l'agent | Contextes académiques par matière |
| generate_study_schedule | Contextes récupérés | Résumé du planning : validité, séances, score et tâches restantes |

Les deux outils sont exposés au LLM. D'autres fonctions Python réalisent les sous-étapes de calcul : calendrier, décomposition, génération de candidats, validation et export. Le LLM ne peut ni enregistrer ni approuver directement le résultat.

### 7.2 Intégration des composants

L'interface construit un profil étudiant à partir des fonctions de P2. L'agent exploite les données structurées reconstruites depuis ChromaDB et le retriever de P1, puis transmet les contextes académiques par matière au pipeline de P3. Le moteur de planification conserve la responsabilité des contraintes et du scoring ; l'agent ne remplace pas ces algorithmes par une génération libre de texte.

### 7.3 Orchestration LangGraph et état

Les fichiers `src/graphs/state.py` et `src/graphs/planning_graph.py` définissent l'état partagé (profil, données académiques, planning, traces et erreurs) et les transitions du workflow.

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

### 7.4 Human-in-the-loop et checkpointing

Le mécanisme `interrupt()` suspend le graphe avant la sauvegarde. `InMemorySaver` conserve son état et un `thread_id` identifie l'exécution. L'interface reprend le même workflow avec `Command(resume=decision)`.

- **Approuver** : autorise la sauvegarde et l'export.
- **Refuser** : termine l'exécution sans enregistrer le nouveau planning.
- **Modifier** : termine l'exécution courante et permet de modifier le formulaire avant une nouvelle génération. Il ne s'agit pas encore d'une replanification incrémentale automatique.

### 7.5 Interface Streamlit

Le fichier `app.py` s’appuie sur `src/ui/preferences_form.py` pour collecter les préférences, matières, difficultés, examens, indisponibilités et calendriers ICS. Il déclenche le workflow et présente les séances sous forme de calendrier hebdomadaire, liste et répartition par matière. Il affiche également le persona, le score, les tâches non planifiées, les événements occupés et les détails de validation. La progression de la génération remonte via `src/progress.py` et le flux `custom` de `graph.stream()` ; elle indique les étapes du traitement, pas une estimation du temps restant.

### 7.6 Sauvegarde et export ICS

Après approbation, le profil et le planning sont sauvegardés dans `data/students/<student_id>/` (`profile.json`, `schedule.json`, `schedule.ics`). Le module `src/tools/export_tools.py` convertit les séances en événements ICS téléchargeables depuis l'interface. L'import effectif dans un agenda externe reste à vérifier.

### 7.7 Observabilité et intégration

Le retriever est mis en cache avec `lru_cache`. Les logs permettent de suivre les appels aux outils, le nombre de passages RAG récupérés, les tentatives de décomposition LLM, les erreurs, les fallbacks, les durées de décomposition et la validation finale. L'interface expose les traces techniques dans une section dédiée. Les tests manuels end-to-end et les mesures disponibles sont présentés en section 11.

### 7.8 Mémoire et adaptation (intégration P2/P3)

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
│   ├── memory/                 # Mémoire étudiante
│   ├── ui/                     # Formulaire et affichage
│   └── progress.py             # Progression du workflow
├── tests/                      # Tests automatisés
├── evaluation/                 # Audit complet (audit_full.py), audits texte libre et résultats
└── docs/                       # Documentation complémentaire
```

## 10. Installation et exécution

### Prérequis

Python 3.10 ou supérieur (3.11 recommandé), Ollama installé, accès aux modèles lors de leur premier téléchargement.

### Démarrage rapide (5 commandes)

Depuis la racine du dépôt, sous Windows PowerShell, avec Ollama installé et son service actif :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
ollama pull mistral:latest
streamlit run app.py
```

Sous Linux/macOS, remplacer la deuxième commande par `source .venv/bin/activate`. Les valeurs par défaut permettent une exécution locale ; pour personnaliser la configuration, copier `.env.example` vers `.env` si nécessaire.

Démarrer Ollama si le service n'est pas déjà actif (`ollama serve`, dans un terminal séparé).

La configuration prévoit notamment :

```dotenv
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=mistral:latest
```

La variable EMBEDDING_MODEL de .env.example correspond à une configuration historique : le RAG actuel utilise directement multilingual-e5-small dans son code. Il n'est donc pas nécessaire de télécharger nomic-embed-text pour ce pipeline.

Pour reconstruire la base académique et l'index :

```bash
python -m src.ingestion.pipeline
python -m src.rag.ingestion
```

Attention : cette reconstruction régénère les données extraites des PDF ; conserver une copie des éventuels examens et horaires ajoutés séparément. Pour les PDF nécessitant l'OCR, installer également OCRmyPDF et ses dépendances système.

Après une reconstruction, relancer l’application avec `streamlit run app.py`.

L’index est déjà présent dans l’archive livrée ; la reconstruction est donc facultative pour une première démonstration. Le modèle E5 doit néanmoins être accessible localement ou téléchargeable.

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
| Audit | Le script d'audit complet fonctionne en mode simulé et son contrôleur détecte les fautes (`tests/test_audit_full.py`) |

Commande :

```bash
python -m pytest -q
```

### Résultats mesurés

Le 8 décembre 2026, l'exécution locale sous Windows a donné **43 tests réussis sur 43 en 1,90 seconde**, avec 17 avertissements de dépréciation non bloquants. Ces tests couvrent principalement P2 et P3 ; ils ne constituent pas une couverture complète du workflow P4.

| Scénario fonctionnel manuel | Résultat attendu | Résultat observé |
|---|---|---|
| Génération avec une matière | Planning valide non vide | Réussie |
| Génération avec plusieurs matières | Séances pour plusieurs matières | Réussie |
| Recherche RAG | Contexte pertinent par matière | 5 passages par matière dans les essais observés |
| Appel des deux outils | Deux appels présents dans les traces | Traces des deux outils présentes |
| Attribution du persona | Persona correspondant aux préférences | Balanced et Deadline-Driven observés |
| Respect des indisponibilités | Aucune séance pendant la période bloquée | Vérifié sur un scénario avec journée bloquée |
| Respect de la charge quotidienne | Charge inférieure ou égale au maximum | Vérifié sur les plannings examinés |
| Approbation | Sauvegarde et téléchargement autorisés | Téléchargement ICS proposé |
| Refus | Fin sans nouvelle sauvegarde | Fin du workflow observée ; absence d'écriture à confirmer par comparaison des fichiers |
| Modification | Retour au formulaire | Retour au formulaire et possibilité de régénérer |
| Export ICS | Événements correspondant aux séances | Fichier généré et contenu inspecté : cinq événements sans chevauchement sur un essai |

Un audit partiel de la version du 8 décembre a également relevé 90 tests réussis ; la suite complète n’a pas été exécutée dans cet environnement en raison de dépendances manquantes. Les tests du formulaire, de l’affichage, du chargement académique et du script d'audit ont été ajoutés depuis les premiers essais. Les tests automatisés dédiés à l’ingestion, au RAG, au workflow complet et à l’export restent à compléter. Les scénarios manuels ci-dessus ne remplacent pas ces tests de régression.

### Audit complet sur 30 étudiants synthétiques

Un audit de bout en bout a été réalisé le 8 décembre 2026 avec `mistral:latest` (`python -m evaluation.audit_full --n 30 --seed 42`). Il suit le chemin de l'application (formulaire, texte libre, persona, graphe LangGraph, agent et outils, pause de validation) et vérifie chaque planning contre la vérité terrain de l'étudiant. Le script n'approuve jamais : les chemins d'approbation, de refus et d'export ne sont donc pas exercés par cet audit. Le compte rendu complet se trouve dans `evaluation/results/full_audit_*/compte_rendu.md`.

| Indicateur | Mesure | Cible |
|---|---:|---:|
| Plannings sans aucune violation de contrainte dure | 100 % | 100 % |
| Scénarios entièrement réussis | 80 % | 90 % (non atteinte) |
| Textes libres correctement compris | 100 % | 85 % |
| Persona conforme au profil de travail | 100 % | 90 % |
| Couverture moyenne des tâches de révision | 90 % | 80 % |
| Agent : appel des 2 outils, dans l'ordre | 100 % | 100 % |
| Validation humaine : pause atteinte, aucune écriture avant accord | 100 % | 100 % |
| Temps moyen pour produire un planning | 33,3 s (médiane 33,2 s) | — |

Ces mesures portent sur des étudiants synthétiques ; elles ne remplacent pas une étude avec de vrais utilisateurs.

### Performances observées (essais historiques)

| Mesure | Résultat |
|---|---:|
| Décomposition pédagogique, une matière | 28,81 à 53,88 s |
| Décomposition pédagogique, deux matières | 52,29 à 96,75 s |
| Dernier essai à deux matières | 10 tâches, 11 après découpage, validation positive |

Ces durées proviennent des logs de décomposition de premiers essais sur Qwen2.5:3b exécuté sur CPU, avant le passage à Mistral. Elles ne représentent pas la latence totale de génération. Les essais utilisent des matières et contextes différents ; il ne s'agit pas d'un benchmark contrôlé. La mesure de référence actuelle est le temps moyen de l'audit complet ci-dessus.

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
| Import ICS enregistré avant approbation du planning | Envisager une zone temporaire avant sauvegarde définitive |
| Latence des appels LLM séquentiels sur CPU (environ 33 s en moyenne par planning) | Instrumenter les étapes, mettre en cache les ressources et réutiliser les tâches lorsque pertinent |
| Évaluation sur étudiants synthétiques uniquement ; 80 % des scénarios entièrement réussis (cible 90 %) | Analyser les échecs, mener une étude utilisateur et compléter les tests des chemins d'approbation, de refus et d'export |
| Validation de certains cas limites | Renforcer le contrôle des dates de séances et des bornes des indisponibilités récurrentes |

### Protection des données

Les données académiques communes et les profils individuels sont séparés. L'utilisation d'Ollama local limite le transfert de contexte à un service distant lorsque le serveur est effectivement local. Les profils et plannings sont enregistrés sur le disque.

Le prototype ne met toutefois pas en place d'authentification ni de contrôle d'accès multi-utilisateur complet. Il est destiné à un usage de démonstration ou local ; un déploiement partagé nécessiterait une sécurisation des données personnelles et une vérification des droits de diffusion des documents pédagogiques.

## 14. Conclusion

Course Planning Tutor illustre l'intérêt d'une architecture hybride combinant IA générative, recherche documentaire et méthodes algorithmiques déterministes. Le RAG enrichit la compréhension du contenu des matières ; le LLM transforme ce contenu en objectifs de révision ; le moteur ToT explore des solutions sous contraintes, tandis que LangGraph garantit une intervention humaine avant l'enregistrement.

L'apport principal du projet est de ne pas réduire la planification à la génération de texte par un LLM : il produit un calendrier structuré, personnalisable, vérifiable et exportable. Le prototype constitue une base fonctionnelle de planification, dont l'efficacité pédagogique réelle devra être confirmée par des tests complémentaires et des retours d'étudiants.
