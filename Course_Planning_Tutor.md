# Course Planning Tutor — GRP04

**IMT Mines Alès — 2IA — Agentic AI**  
Équipe : Kenza Mouktabil, Rihab Semmar, Chloé Desvignes, Bastien Moriconi.  
Démonstration : 9 décembre 2026.  
Repository : https://github.com/chloe-dvs/Projet_Agent_IA.git

## 1. Objectif et périmètre

Les étudiants doivent concilier plusieurs matières, les examens et un temps de révision limité. Le système génère un planning personnalisé avec des objectifs pédagogiques par séance, puis l'adapte selon les progrès et les nouvelles contraintes.

Le MVP cible la filière 2IA. Deux agents, pas de persona administrateur, collecte manuelle des documents Campus, traitement automatisé, cinq personas maximum, formulaire et texte libre, import personnel ICS facultatif, export ICS après approbation. Pas de connexion directe à Campus ni de synchronisation Google Calendar.

## 2. Architecture globale

```mermaid
flowchart TD
 A[Campus - téléchargement manuel] --> B[Documents bruts PDF CSV Excel ICS]
 B --> C[Agent 1 - Academic Data Agent / ReAct]
 C --> D{Validation par le groupe}
 D -->|Correction| C
 D -->|Approbation| E[(ChromaDB - syllabi et embeddings)]
 D -->|Approbation| F[(JSON - modules EDT examens)]
 S[Étudiant - Streamlit] --> G[Préférences formulaire et texte libre]
 S --> H[Planning personnel ICS facultatif]
 G --> I[Persona matching]
 G --> J[Calcul des créneaux libres]
 H --> J
 F --> J
 E --> K[Agent 2 - RAG et décomposition des tâches]
 F --> K
 I --> L[Planning et Tree of Thoughts]
 J --> L
 K --> L
 M[(Mémoire individuelle)] <--> K
 L --> N[Validation Python et scoring]
 N --> O{Approbation étudiant - HITL}
 O -->|Modifications| G
 O -->|Refus| X[Fin sans sauvegarde du plan]
 O -->|Approbation| P[Sauvegarde et export ICS]
 P --> M
 P --> Q[Feedback et progression]
 Q --> K
```

Les deux workflows sont orchestrés avec LangGraph et LangChain, avec Ollama Qwen2.5:3b. L'Agent 1 fonctionne offline, lors de la construction ou mise à jour de la base commune. L'Agent 2 fonctionne online à chaque demande étudiante. Les logs et tests couvrent les deux workflows.

## 3. Collecte et base académique commune

| Source Campus | Format privilégié | Contenu |
|---|---|---|
| Syllabi | PDF | Descriptions, chapitres, objectifs, prérequis disponibles |
| Liste des modules | PDF/Excel | Identifiants, noms, coefficients disponibles |
| EDT académique | ICS/CSV | Cours, TP, TD |
| Calendrier examens | PDF/CSV/Excel/ICS | Dates, horaires, durées disponibles |

Télécharger les fichiers originaux et les déposer dans `data/raw/`. Si le syllabus est une page sans export, utiliser Ctrl+P puis enregistrer en PDF. Si les examens sont déjà identifiables dans l'EDT, un fichier séparé n'est pas nécessaire. Aucun JSON final à saisir manuellement. Les formats réels Campus restent à vérifier.

### Stockage

- ChromaDB : texte des syllabi, chunks, embeddings nomic-embed-text, métadonnées (module_id, programme, source, chapitre si disponible).
- `modules.json` : liste exhaustive des modules, chapitres, coefficients et objectifs disponibles.
- `timetable.json` : événements académiques normalisés.
- `exams.json` : dates et horaires exacts des examens.
- `profiles.json` : configuration commune des cinq personas et pondérations, distincte de la base académique.
- Mémoire individuelle : préférences, persona attribué, calendrier personnel, indisponibilités, plans approuvés et progression. Ne jamais mélanger ces données avec la base commune.

Exemple illustratif (dates fictives) :

```json
{"id":"BAYES","name":"Bayesian Statistics","programme":"2IA","chapters":["Bayesian Inference","Conjugate Priors","Gibbs Sampling"]}
```

```json
{"module_id":"BAYES","start":"2026-12-04T09:00:00+01:00","end":"2026-12-04T11:00:00+01:00"}
```

Le RAG répond aux questions sémantiques (quoi réviser). Les JSON répondent aux questions exactes et exhaustives (quand a lieu un examen, quels modules existent).

## 4. Agent 1 — Academic Data Agent

Pattern ReAct : choisir les outils adaptés au format, observer les résultats, corriger les erreurs, structurer et valider les données. Présenter les données extraites au groupe avant écriture/indexation. Après approbation, sauvegarder les JSON et construire ChromaDB.

| Tool | Input | Output | Technologie |
|---|---|---|---|
| list_documents | dossier | fichiers | Python |
| extract_pdf | PDF | texte | pypdf |
| extract_excel_csv | fichier | données tabulaires | pandas/openpyxl |
| parse_ics | ICS | événements | icalendar |
| extract_academic_data | texte | AcademicData | LLM/Pydantic |
| validate_academic_data | données | rapport | Python |
| index_documents | documents approuvés | index | ChromaDB/embeddings |
| save_academic_data | données approuvées | JSON | Python |

```mermaid
flowchart TD
 A[Documents bruts] --> B[ReAct - choix du tool]
 B --> C[Extraction]
 C --> D[Structured output Pydantic]
 D --> E{Données valides?}
 E -->|Non| B
 E -->|Oui| F{Approbation groupe}
 F -->|Correction| B
 F -->|Oui| G[Chunking et embeddings]
 G --> H[(ChromaDB)]
 F -->|Oui| I[(JSON structurés)]
```

Limiter les tentatives et signaler les informations absentes plutôt que les inventer.

## 5. Agent 2 — Revision Planning Agent

### Inputs étudiants

| Input | Format | Obligatoire |
|---|---|---|
| Filière | 2IA | Oui |
| Modules à réviser | Sélection multiple | Oui |
| Période | Début et fin | Oui |
| Maximum de révision par jour | Heures | Oui |
| Horaires autorisés | Début au plus tôt, fin au plus tard | Oui |
| Durée idéale de séance | 30/60/90/120 min | Oui |
| Week-end autorisé | Booléen | Oui |
| Organisation | Rigoureuse/flexible | Oui |
| Priorité | Deadline/difficulté/équilibre | Oui |
| Niveau de maîtrise par module | Échelle 1–5 | Recommandé |
| Indisponibilités ponctuelles | Date entière ou intervalle | Non |
| Planning personnel | Import .ics | Non |
| Préférences supplémentaires | Texte libre | Non |

Exemple : « Je ne suis pas disponible samedi, mardi j'ai sport de 18h à 20h et je veux travailler davantage Bayes. » Le LLM extrait les contraintes avec Pydantic. Résoudre les jours en dates exactes selon la période et demander clarification en cas d'ambiguïté. Le formulaire doit permettre d'ajouter plusieurs indisponibilités, même sans calendrier personnel.

### Personas

Le persona est déduit des préférences, non choisi directement par l'étudiant. Matching déterministe recommandé pour le MVP.

| Persona | Description | Urgence | Difficulté | Régularité | Équilibre | Flexibilité |
|---|---|---:|---:|---:|---:|---:|
| Structured | Horaires fixes et réguliers | .20 | .15 | .40 | .15 | .10 |
| Deadline-Driven | Examens imminents | .50 | .20 | .10 | .10 | .10 |
| Flexible | Organisation adaptable | .20 | .15 | .10 | .15 | .40 |
| Balanced | Équilibre matières et charge | .20 | .20 | .15 | .35 | .10 |
| Improvement-Focused | Notions les moins maîtrisées | .20 | .50 | .10 | .10 | .10 |

Pondérations proposées, non validées scientifiquement. Définir les règles de matching et de départage ensemble.

### Calcul des disponibilités

Fusionner EDT académique, examens, calendrier personnel ICS et indisponibilités manuelles. Soustraire les intervalles occupés des plages autorisées. Respecter les week-ends et le maximum quotidien lors de l'allocation des séances. Utiliser `icalendar` et `recurring-ical-events` pour les récurrences; normaliser les fuseaux horaires et événements journée entière.

Exemple : cours 8h–16h, rendez-vous 16h–17h, sport 18h–19h, fin autorisée 22h. Créneaux libres 17h–18h et 19h–22h, soit 4h. Avec maximum 3h, programmer par exemple 17h–18h et 19h–21h.

### RAG et Planning

Récupérer les syllabi filtrés par module, les objectifs et les chapitres. Le LLM décompose les objectifs en tâches avec durée estimée, priorité, deadline et objectif vérifiable. Les dates proviennent des données structurées, pas du LLM.

| Tâche illustrative | Durée | Priorité |
|---|---:|---|
| Comprendre prior et posterior | 60 min | Haute |
| Exercices Beta-Bernoulli | 90 min | Haute |
| Réviser Gibbs Sampling | 60 min | Moyenne |
| Comprendre RAG | 60 min | Haute |
| Réviser LangGraph | 60 min | Moyenne |

### Tree of Thoughts

Explorer plusieurs stratégies (deadline-first, balanced, weakness-first), développer des états partiels en ajoutant des séances, évaluer chaque niveau, éliminer les branches non faisables et conserver les meilleures branches (beam search borné). Le LLM propose les tâches/stratégies; Python vérifie et score les allocations. Pour revendiquer ToT, montrer les alternatives et l'évaluation intermédiaire, pas uniquement trois plans indépendants.

```mermaid
flowchart TD
 A[Tasks + slots + persona] --> B[Deadline first]
 A --> C[Balanced]
 A --> D[Weakness first]
 B --> E[Partial schedules]
 C --> F[Partial schedules]
 D --> G[Partial schedules]
 E --> H[Validate and score]
 F --> H
 G --> H
 H --> I[Prune and expand best branches]
 I --> J[Best feasible schedule found]
```

Hard constraints : aucun chevauchement entre séances ou avec événements, indisponibilités respectées, maximum quotidien, horaires autorisés, révisions avant examen, week-end autorisé. Soft preferences : durée idéale, régularité, équilibre, difficulté, flexibilité, période préférée.

Score : `S(P) = wu*U(P) + wd*D(P) + wr*R(P) + wb*B(P) + wf*F(P)` avec sous-scores normalisés entre 0 et 1. Tenir compte de la couverture des tâches pour éviter de favoriser un plan vide. Les formules précises restent à définir et tester. Le meilleur plan est le meilleur trouvé dans le budget de recherche, pas nécessairement l'optimum global. Si temps insuffisant, afficher les tâches non planifiées et demander un arbitrage.

## 6. Workflow LangGraph, HITL et mémoire

```mermaid
flowchart TD
 A([START]) --> B[Load student memory]
 B --> C[Process preferences]
 C --> D{Missing information?}
 D -->|Yes| E[Clarification]
 E --> C
 D -->|No| F[Persona matching]
 F --> G[Retrieve academic data and RAG]
 G --> H[Task decomposition]
 H --> I[Calculate available slots]
 I --> J[ToT exploration]
 J --> K[Validate and score]
 K --> L{Feasible?}
 L -->|No| M[Explain limitations or bounded retry]
 M -->|Retry| J
 M -->|Stop| Z([END])
 L -->|Yes| N[Display proposed schedule]
 N --> O{Human approval}
 O -->|Changes| C
 O -->|Reject| Z
 O -->|Approve| P[Save plan and export ICS]
 P --> Q[Update memory]
 Q --> Z
```

HITL : `interrupt()` et `Command(resume=...)`, checkpointer et thread_id. Agent 1 : membre du groupe approuve avant écriture/indexation. Agent 2 : étudiant approuve avant sauvegarde/export; nouvelle approbation pour chaque plan modifié. Les écritures de profil/feedback doivent également correspondre à une action explicitement approuvée. Aucun plan refusé ne remplace le dernier plan approuvé.

Mémoire : checkpointer LangGraph pour l'état d'exécution (InMemorySaver perdu au redémarrage), JSON pour persistance du profil, plans et progression. Isoler les étudiants. Ne conserver les calendriers personnels qu'avec accord.

Replanning : charger le dernier plan approuvé, conserver les tâches terminées, intégrer les nouvelles contraintes et replanifier les tâches restantes. Déclencheurs : feedback, séance manquée/partielle, nouvelle indisponibilité, modification d'examen. Pas de surveillance automatique Campus dans le MVP.

## 7. Répartition des quatre personnes

### P1 — Academic Data & RAG

- Collecter et organiser les fichiers Campus avec le groupe.
- Développer les parsers PDF/CSV/Excel/ICS académiques.
- Extraire modules, chapitres, objectifs, dates; structurer et valider avec Pydantic.
- Implémenter Agent 1 ReAct, workflow et approbation avant écriture.
- Chunking, embeddings, ChromaDB et retriever filtré par module.
- Tester extraction, intégrité des données et pertinence RAG.

Fichiers : `agents/academic_agent.py`, `graphs/academic_graph.py`, `rag/ingestion.py`, `rag/retriever.py`, `tools/document_tools.py`, `tools/academic_tools.py`, `scripts/build_knowledge_base.py`, tests académiques/RAG.

Interfaces : `get_modules(programme)`, `get_exam_dates(module_ids)`, `get_academic_calendar(start_date, end_date)`, `retrieve_syllabus(module_id, query)`.

Livrable : base commune fonctionnelle et API de lecture.

### P2 — Preferences & Personas

- Formulaire Streamlit : modules, période, contraintes, maîtrise, préférences.
- Ajout d'indisponibilités ponctuelles et upload ICS personnel facultatif.
- Champ texte libre, extraction LLM/Pydantic, clarification des ambiguïtés.
- Définir les cinq personas, pondérations et matching.
- Persistance du profil, formulaire feedback et progression.
- Tester validation et matching.

Fichiers : `ui/preferences_form.py`, `ui/feedback_form.py`, `personas/profiles.json`, `personas/matching.py`, `tools/preference_tools.py`, `memory/student_memory.py`, tests préférences/personas.

Interfaces : `extract_preferences(text)`, `validate_preferences(preferences)`, `match_persona(preferences)`, `get_persona_weights(persona_id)`, `load_student_profile(student_id)`, `save_student_profile(student_id, profile)`, `update_progress(student_id, feedback)`.

Livrable : StudentProfile validé, persona, contraintes et progression.

### P3 — Planning & Optimization

- Parser le calendrier personnel, fusionner les événements et calculer les créneaux libres.
- Décomposer les objectifs RAG en tâches avec le LLM, estimer durées et priorités.
- Implémenter contraintes strictes, génération de plans partiels, ToT, pruning et scoring.
- Sélectionner le meilleur plan faisable, signaler tâches non planifiées.
- Tester calendriers, contraintes, scoring et recherche.

Fichiers : `planning/task_decomposition.py`, `planning/tree_of_thoughts.py`, `planning/constraints.py`, `planning/scoring.py`, `tools/calendar_tools.py`, `tools/scheduling_tools.py`, tests calendrier/planning/scoring.

Interfaces : `parse_personal_calendar(file)`, `calculate_available_slots(calendars, preferences)`, `decompose_tasks(modules, learning_objectives)`, `generate_candidates(tasks, slots, persona)`, `validate_schedule(schedule, constraints)`, `score_schedule(schedule, weights)`, `select_best_schedule(candidates)`.

Livrable : StudySchedule, score, rapport de validation et tâches restantes.

### P4 — Orchestration & Integration

- Configurer Ollama/LangChain et définir le StateGraph de l'Agent 2.
- Intégrer tools académiques, RAG, préférences, personas et planning.
- Transitions conditionnelles, tool calling, checkpointer, thread_id, HITL.
- Affichage Streamlit du planning, sauvegarde approuvée et export ICS.
- Replanning, logs, tests d'intégration et préparation démo.
- Commencer avec mocks sans attendre les autres.

Fichiers : `app.py`, `config.py`, `agents/planning_agent.py`, `graphs/planning_graph.py`, `graphs/state.py`, `tools/export_tools.py`, `ui/schedule_view.py`, `utils/logging.py`, tests workflow/export.

Interfaces : `run_planning_agent(student_request)`, `approve_schedule(thread_id, decision)`, `save_schedule(student_id, schedule)`, `export_ics(schedule)`, `replan(student_id, feedback)`.

Livrable : application complète de bout en bout.

### Dépendances et travail parallèle

P1 fournit AcademicData et LearningObjectives; P2 fournit StudentProfile et StudyPersona; P3 utilise ces contrats pour produire StudySchedule; P4 orchestre les trois lots. Définir `schemas.py` et signatures ensemble avant développement. Les quatre lots ne sont pas attribués nominativement.

## 8. Squelette du repository

```text
Course-Planning-Tutor/
├── README.md
├── requirements.txt
├── .gitignore
├── .env.example
├── app.py
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── schemas.py
│   ├── agents/
│   │   ├── academic_agent.py
│   │   └── planning_agent.py
│   ├── graphs/
│   │   ├── academic_graph.py
│   │   ├── planning_graph.py
│   │   └── state.py
│   ├── rag/
│   │   ├── ingestion.py
│   │   └── retriever.py
│   ├── personas/
│   │   ├── profiles.json
│   │   └── matching.py
│   ├── planning/
│   │   ├── task_decomposition.py
│   │   ├── tree_of_thoughts.py
│   │   ├── constraints.py
│   │   └── scoring.py
│   ├── tools/
│   │   ├── document_tools.py
│   │   ├── academic_tools.py
│   │   ├── preference_tools.py
│   │   ├── calendar_tools.py
│   │   ├── scheduling_tools.py
│   │   └── export_tools.py
│   ├── memory/student_memory.py
│   ├── ui/
│   │   ├── preferences_form.py
│   │   ├── feedback_form.py
│   │   └── schedule_view.py
│   └── utils/logging.py
├── data/
│   ├── raw/
│   │   ├── syllabi/
│   │   ├── modules.pdf
│   │   ├── timetable.ics
│   │   └── exams.csv
│   ├── academic/
│   │   ├── chromadb/
│   │   ├── modules.json
│   │   ├── timetable.json
│   │   └── exams.json
│   ├── students/student_001/
│   │   ├── preferences.json
│   │   ├── personal_calendar.ics
│   │   ├── study_plan.json
│   │   ├── study_plan.ics
│   │   └── progress.json
│   └── examples/
│       ├── sample_student.json
│       └── sample_calendar.ics
├── scripts/build_knowledge_base.py
├── tests/
│   ├── test_academic_agent.py
│   ├── test_rag.py
│   ├── test_preferences.py
│   ├── test_personas.py
│   ├── test_calendar.py
│   ├── test_planning.py
│   ├── test_scoring.py
│   ├── test_workflow.py
│   └── test_export.py
├── evaluation/
│   ├── scenarios.json
│   ├── results.csv
│   └── evaluation_report.md
├── docs/
│   ├── architecture.md
│   └── ai_usage.md
└── logs/
```

Ajouter les `__init__.py` dans les packages Python selon besoin.

## 9. Contrats Pydantic communs — proposition de schemas.py

```python
from datetime import date, datetime, time
from typing import Optional, Literal
from pydantic import BaseModel, Field

class Module(BaseModel):
    id: str
    name: str
    programme: str = "2IA"
    coefficient: Optional[float] = None
    chapters: list[str] = Field(default_factory=list)
    learning_objectives: list[str] = Field(default_factory=list)

class Exam(BaseModel):
    module_id: str
    start: datetime
    end: Optional[datetime] = None

class CalendarEvent(BaseModel):
    title: str
    start: datetime
    end: datetime
    source: Literal["academic", "personal", "manual"]

class AcademicData(BaseModel):
    modules: list[Module]
    exams: list[Exam]
    timetable: list[CalendarEvent]

class Unavailability(BaseModel):
    date: date
    all_day: bool = True
    start: Optional[time] = None
    end: Optional[time] = None

class StudentPreferences(BaseModel):
    programme: str = "2IA"
    selected_modules: list[str]
    start_date: date
    end_date: date
    max_daily_hours: float = Field(default=3, gt=0)
    earliest_time: time = time(8, 0)
    latest_time: time = time(21, 0)
    session_duration: int = Field(default=60, gt=0)
    allow_weekend: bool = True
    organization_style: Literal["structured", "flexible"] = "flexible"
    priority: Literal["deadline", "weakness", "balanced"] = "balanced"
    unavailability: list[Unavailability] = Field(default_factory=list)
    personal_calendar_path: Optional[str] = None
    additional_preferences: str = ""
    mastery_levels: dict[str, int] = Field(default_factory=dict)

class StudyPersona(BaseModel):
    id: str
    name: str
    description: str
    weights: dict[str, float]

class StudentProfile(BaseModel):
    student_id: str
    preferences: StudentPreferences
    persona: Optional[StudyPersona] = None

class RevisionTask(BaseModel):
    id: str
    module_id: str
    title: str
    objective: str
    estimated_duration: int = Field(gt=0)
    priority: float
    deadline: Optional[datetime] = None

class AvailableSlot(BaseModel):
    start: datetime
    end: datetime

class StudySession(BaseModel):
    id: str
    task_id: str
    module_id: str
    objective: str
    start: datetime
    end: datetime
    status: Literal["pending", "completed", "partial", "missed"] = "pending"

class ValidationReport(BaseModel):
    is_valid: bool
    violations: list[str] = Field(default_factory=list)

class StudySchedule(BaseModel):
    student_id: str
    sessions: list[StudySession]
    score: float = Field(ge=0, le=1)
    unscheduled_tasks: list[str] = Field(default_factory=list)
    validation: ValidationReport
    approved: bool = False

class StudentFeedback(BaseModel):
    session_id: str
    completion_status: Literal["completed", "partial", "missed"]
    objective_achieved: bool
    difficulty: int = Field(ge=1, le=5)
    comment: str = ""
```

Squelette non testé, à compléter avec validations croisées des dates, horaires, mastery_levels, identifiants, poids et fuseaux horaires. Définir les unités des durées en minutes et la politique de fractionnement des tâches.

## 10. Stack et lancement

| Technologie | Rôle |
|---|---|
| Ollama / Qwen2.5:3b | LLM local, extraction, tool calling, décomposition |
| LangChain | Tools, messages, structured output |
| LangGraph | StateGraph, transitions, HITL, checkpointer |
| ChromaDB / nomic-embed-text | Index vectoriel et embeddings |
| Pydantic | Contrats et validation |
| pypdf, pandas, openpyxl | Extraction des documents |
| icalendar, recurring-ical-events | Import/export et récurrences |
| Streamlit | Interface |
| pytest, logging | Tests et observabilité |

`requirements.txt` proposé :

```text
langchain
langchain-core
langchain-ollama
langchain-chroma
langchain-text-splitters
langgraph
chromadb
pydantic
pypdf
pandas
openpyxl
icalendar
recurring-ical-events
streamlit
python-dotenv
pytest
```

Commandes envisagées après installation d'Ollama et développement des scripts :

```bash
pip install -r requirements.txt
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
python -m scripts.build_knowledge_base
streamlit run app.py
```

Figer les versions compatibles après tests. Qwen2.5:7b peut servir de fallback si les machines le permettent.

## 11. Organisation Git

`main` stable, `develop` intégration, branches `feature/academic-rag`, `feature/preferences-personas`, `feature/planning-tot`, `feature/langgraph-integration`. Pull requests et intégration progressive. Définir les schemas avant de diverger.

```gitignore
.venv/
__pycache__/
.env
.pytest_cache/
data/students/
data/academic/chromadb/
logs/
```

Ne pas publier de calendriers personnels ni de données réelles d'étudiants. Vérifier les droits de partage des documents Campus, même sur un dépôt privé. Fournir des exemples synthétiques reproductibles.

## 12. Tests et évaluation

| ID | Scénario | Attendu |
|---|---|---|
| T01 | Ingestion PDF | Extraction et indexation correctes |
| T02 | Recherche RAG | Objectifs pertinents |
| T03 | Texte libre | Préférences structurées valides |
| T04 | Organisation rigoureuse | Persona cohérent |
| T05 | Import ICS | Événements récupérés |
| T06 | Samedi indisponible | Aucune séance samedi |
| T07 | Maximum 3h/jour | Limite respectée |
| T08 | Examen imminent | Révisions avant examen, priorité adaptée |
| T09 | Temps insuffisant | Alerte et tâches non planifiées |
| T10 | Refus du plan | Aucune sauvegarde du plan refusé |
| T11 | Approbation | Sauvegarde et export ICS |
| T12 | Nouvelle indisponibilité | Planning adapté |
| T13 | Séance non terminée | Objectif restant reprogrammé |
| T14 | Deux étudiants | Isolation des données |

Métriques cibles (pas des résultats mesurés) :

- Objectifs atteints ≥ 85 % : nombre d'objectifs atteints / nombre d'objectifs évalués × 100, via feedback après séance.
- Respect des contraintes strictes : 100 % des plans acceptés.
- Taux de réussite des scénarios techniques ≥ 90 % (proposition).
- Satisfaction REX ≥ 4/5 (proposition).
- Notes d'examens : indicateur complémentaire à long terme, pas de causalité démontrable avant la démo.

Tracer les appels tools, transitions, erreurs, décisions HITL, scores et temps d'exécution sans enregistrer inutilement les données personnelles. Prévoir au moins deux tools effectivement appelés par l'agent, dont un non-retrieval. Documenter les résultats réellement mesurés, l'usage de l'IA et les limites.

## 13. Roadmap jusqu'au 9 décembre

| Date | Objectif |
|---|---|
| 1 décembre | Architecture, rôles, schemas, branches, données fictives |
| 2–4 décembre | Développement parallèle |
| 5 décembre | Première intégration |
| 6 décembre | Workflow complet, HITL, ICS |
| 7 décembre | Tests, corrections, mesures |
| 8 décembre | README, documentation, répétition |
| 9 décembre | Démonstration finale |

## 14. Démonstration en trois étapes

1. Academic Knowledge Base : montrer les fichiers bruts, choix des tools de l'Agent 1, validation, JSON, ChromaDB et exemple de retrieval.
2. Personalized Planning : sélectionner des modules, saisir préférences, importer ICS personnel, ajouter une indisponibilité samedi; montrer persona, tâches RAG, créneaux, branches ToT, scores et planning faisable.
3. HITL et Adaptive Replanning : ajouter une indisponibilité mercredi, adapter le plan, approuver, sauvegarder et exporter ICS. Montrer les logs et résultats des tests.

## 15. Priorités, risques et décisions à valider

P0 : extraction académique, RAG, formulaire, personas, indisponibilités, import ICS facultatif côté étudiant, créneaux, décomposition, ToT borné, validation, LangGraph, HITL, export, logs/tests, replanning simple. P1 : extraction avancée du texte libre, historique détaillé. Hors MVP : autres filières, connexion Campus et synchronisation directe des calendriers.

| Risque | Fallback |
|---|---|
| Structured output/tool calling fragile sur 3b | Pydantic, retries bornés, 7b si possible |
| Documents incomplets ou non parsables | Correction humaine, signaler les champs absents |
| Contraintes violées | Validation Python avant approbation |
| Recherche trop lente | Limiter profondeur, beam width et temps |
| Intégration tardive | Schemas communs, mocks, intégration dès le 5 |

À faire ensemble : attribuer les lots, collecter les documents, créer le squelette et les branches, valider les schemas/signatures, préparer les fixtures synthétiques, tester Ollama et commencer en parallèle.

**Limites du document :** consolidation des propositions de conception précédentes, pas une implémentation testée. Les formats Campus, règles de matching, formules de scoring, versions des bibliothèques et affectations nominatives restent à valider. Les exemples et scores illustratifs ne constituent pas des résultats expérimentaux.
