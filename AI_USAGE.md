# AI usage declaration
## Tools used :
The tools that we used were : **ChatGPT**, **Gemini** and **Claude**

## Approach : 
### Designing :
For the whole designing of the archutecture we didnt use AI tools to make concept decision, when we had a clear idea on what our architecture looks like, we sent a prompt to chatgpt to generate us a visual model of our architecture.

### Code :
For the code, AI tools were used to optimize the code, help build the structure of the code, and also help with difficult tasks.

### Debugging :
In this case AI was used in cases where we couldnt identify where the problem was and needed extra help with it

### Evaluation :
to complete

### Writing :
AI tools were used correct grammar/spelling errors

### Slides :
AI tools were not used to generate slides

## Key prompts :

### Architecture :
Nous sommes un groupe de quatre étudiants en intelligence artificielle à IMT Mines Alès. Dans le cadre du cours Agentic AI, nous devons développer un projet intitulé « Course Planning Tutor », dont l'objectif est de générer des plannings de révision personnalisés en fonction des matières, des échéances, des difficultés et des disponibilités de l'étudiant.

Nous avons défini notre architecture et réparti le travail en quatre parties :

- P1 : extraction et structuration des données académiques, construction de la base de connaissances et RAG.
- P2 : gestion des préférences, identification des personas et mémoire étudiante.
- P3 : décomposition pédagogique, optimisation des plannings avec Tree of Thoughts, scoring et validation des contraintes.
- P4 : développement de l'agent IA, Tool Calling, orchestration LangGraph, Human-in-the-loop, interface utilisateur, intégration et tests.

À partir de cette répartition, propose-nous un squelette de projet Python pour initialiser notre dépôt GitHub et organiser le travail collaboratif.

Fournis :
- L'arborescence du projet.
- L'organisation des fichiers et des dossiers associés à chaque partie.
- Les modèles de données communs aux quatre composants.
- Les signatures des principales fonctions pour faciliter leur intégration.
- Les fichiers de configuration et de dépendances.
- La structure des dossiers de tests, de données et de documentation.

Ce squelette servira de point de départ commun sur GitHub afin que chaque membre puisse ensuite développer sa propre partie de manière indépendante, tout en assurant la compatibilité entre les différents composants.

### Construction de la base de connaissances :
**Prompt :** Développer un système d’extraction automatique des données académiques à partir des guides pédagogiques et des syllabus au format PDF. Identifier les différents formats de documents, adapter les expressions régulières pour extraire les informations des modules et des matières, gérer les PDF vides ou illisibles et structurer les données selon les modèles définis dans schemas.py, tout en préservant les modules appartenant à différentes spécialités.

**Résultat :** Ce prompt reformulé a permis de développer un système d’extraction automatique des informations académiques : identifiants, intitulés, crédits ECTS, coefficients, prérequis, objectifs pédagogiques, modalités d’évaluation et volumes horaires dans une arborescence de dossier chacun enregistrer dans son propre nouveau pdf
### Profil étudiant et personnalisation :
**Bastien :** Pull la dernière version, ça peut être utile, mais pour le moment ne code rien, juste réponds aux questions.
* Matières révisées : possible de les organiser selon semestre ? Le semestre est présent dans le nom des matières, le premier des nombres de la fin (à vérifier). Il faudrait pouvoir cocher "S8" par exemple que toutes les matières du S8 soient cochées (avec possibilité de les décocher).
* Enlever "travail le weekend", c'est pas réaliste de s'enlever tous les weekends d'office.
* La partie emploi du temps doit être un peu modifiée (je crois que K a oublié de l'implémenter pour le moment) : une question du type "As-tu un emploi du temps à importer ?" avec possibilité de cocher "emploi du temps des cours", "emploi du temps personnel" ou les deux, et il faut bien mettre en forme pour que chloé soit pas perdue, mais ça devrait pas changer grand chose. Si aucun des deux, il faut pouvoir décrire de manière un peu précise l'emploi du temps : pour chaque jour faire saisir la ou les plages indisponibles. Ex : lundi : indisp : 8h-16h & 18h-19h30.

ClaudeOpus5.5 - Moyen : [claude copie les fichiers, les analyse et pose ses questions]
...Trois questions avant de continuer :
Semestres : option (a) ou (b) ?
Grille d'emploi du temps : tu préfères un champ texte par jour (« 8h-16h, 18h-19h30 », que Python décode, avec un message d'erreur si c'est mal écrit), ou un petit tableau Jour / Début / Fin auquel on ajoute des lignes ?
Si l'étudiant importe seulement l'emploi du temps des cours, faut-il quand même lui montrer la grille, pour ses contraintes personnelles comme le sport ? Et garde-t-on « Journées indisponibles » pour les absences ponctuelles (« le 12, je pars ») ?

**Bastien :** (a) fera l'affaire, faut juste faire attention pour le S10 il y a deux filières : ingénieur cogniticien et deep learning.
...(explications)...si un edt complet est fourni, pas de questions spécifiques; si un edt personnel est fourni, questions pour approximer les cours (tableau de plages); si un edt de cours est fourni, questions pour approximer le personnel (tableau de plages); si aucun n'est fourni, questions pour approximer un edt complet (tableau de plages également). Puis tout doit être correctement labellisé.

ClaudeOpus5.5 - Moyen : Compris. Je reformule pour vérifier, puis je te propose comment étiqueter les données, et il me reste une question sur le S10.
L'emploi du temps : les 4 cas...(reformulations et questions)...Au passage, les S8 et S9 ont aussi des identifiants qui distinguent IL et IASD (par exemple 2IA-IL-8.5, 2IA-IASD-9.3). Faut-il aussi les séparer, ou une seule case suffit-elle pour ces semestres ?

**Bastien :** ok pour l'edt, pour les cours, reste uniquement sur les distinctions S8, S9, S10 sinon c'est trop compliqué. Si c'est bon, la dernière chose est de préciser certaines questions qui définissent les personas car elles ne sont pas claires.

### Moteur intelligent de planification
**Prompt :** Je souhaite implémenter le lot P3 détaillé dans le PDF. Identifie les fichiers sur lesquels je dois travailler. En te basant sur la définition des tools et l'organisation du planning que je propose dans le pdf, donne moi une architecture de code pour des fichiers, en cohérence avec le fichier schema.py envoyé par mon collègue.

**Résultat:** 
- Une architecture de chacun des fichiers
- Une proposition de scoring pour notre projet
### Agent, orchestration et intégration
**Prompt :** Dans le cadre de l'intégration des différents composants de notre projet Course Planning Tutor, réalise une analyse technique des implémentations P1, P2 et P3 afin d'identifier les dépendances, les contrats d'interface et les flux de données nécessaires à l'orchestration.

Pour chaque composant, identifie les points d'entrée, les structures de données manipulées, les signatures des fonctions à exploiter ainsi que les préconditions et les dépendances d'exécution.

Distingue les traitements à exécuter en amont du workflow, ceux à exposer comme outils à l'agent et ceux à intégrer directement dans le graphe LangGraph.

Propose un enchaînement cohérent des composants et identifie les informations nécessaires au State partagé, en préservant la modularité du projet et les implémentations existantes.

**Résultat :** L'assistance de l'IA a permis de comprendre le fonctionnement technique des trois composants, d'identifier leurs interfaces et leurs dépendances, puis de définir leur enchaînement dans le workflow global.

## Historique de Git
**c049e39** (HEAD -> main, origin/main, origin/HEAD) Merge branch 'main' of https://github.com/chloe-dvs/Projet_Agent_IA

**8ac437f** delete json file

**ce3ad01** Améliorations préférences

**56d9ab1** Amélioration emploi du temps personnel + préférences

**f98f63b** read me final version

**d8726c8** Correctifs formulaire : heures et suppression du tableau, compréhension du texte libre

**f48fabe** mise à jour P3 avec modif de Bastien

**5c8cca4** Formulaire v2 : semestres, emploi du temps étiqueté, questions de persona, messages d'erreur

**46f19ea** Merge branch 'main' of https://github.com/chloe-dvs/Projet_Agent_IA

**7c81d17** fix rag system

**fec151f** Delete Course_Planning_Tutor.md

**5276d2c** creation de l agent

**f25c92f** data processing

**ac74a5b** personas et préférences v1

**3fe0000** Update planning pipeline and calendar handling

**bc110da** Ajout de : task_decomposition, tree_of_thoughts, scheduling_tools, test_planning et test_scoring

**cf2106d** extraction

**63ec2ec** Merge branch 'main' of https://github.com/chloe-dvs/Projet_Agent_IA

**016ea3f** schema v2.1

**fd45cce** Ajout de planning/constraints et scoring

**f99eec4** Merge branch 'main' of https://github.com/chloe-dvs/Projet_Agent_IA

**0880d84** schema v2

**67f6c35** changement du calendar_tools et de son test

**998ff4f** Ajout du calendar_tool et des tests

**d7f0e4c** Ajout du calendar_tool et des tests

**b393b2a** pdf v2

**9d44423** schema.py fait par claude

**e1a3678** Update .gitignore

**6a92727** squelette du projet

**c75ccd5** md for tasks

**de00377** data

**4a89dfa** Add meeting notes for Réunions

**4d78608** Delete architecture.md

**73c3591** Update README.md

**8439413** Add files via upload

**1d06801** Delete system architecture section from documentation

**13acbd2** Create architecture.md

**333757a** Clarify architecture details in README

**18b148c** Revise README for clarity on agent features and metrics

**81da4cb** Revise success criteria in README

**744e14a** Fix formatting and clarify success criteria in README

**2963041** Fix formatting in README for learning performance criterion

**b142afa** Add success criteria to README

**17bd971** Simplify success criterion section in README

**6afb3be** Update README.md

**a226f8c** Update success criterion with validation rate target

**17cf106** Update success criterion in README.md

**43fc6f6** Enhance agent description in README

**43edfe6** Enhance problem description in README

**d98f34f** Update target user and problem sections in README

**0c5dd0e** Make GitHub URL clickable in README

**d4e2985** Update group information in README

**9439f10** Update README with project information and progress

**3eef9f7** Initial commit

**17bd971** Simplify success criterion section in README

**6afb3be** Update README.md

**a226f8c** Update success criterion with validation rate target

**17cf106** Update success criterion in README.md

**43fc6f6** Enhance agent description in README

**43edfe6** Enhance problem description in README

**d98f34f** Update target user and problem sections in README

**0c5dd0e** Make GitHub URL clickable in README

**d4e2985** Update group information in README

**9439f10** Update README with project information and progress

**3eef9f7** Initial commit

## Each Student Contribution
### P1 – Rihab SEMMAR | Knowledge Base and RAG
- Extraction and validation of 18 PDFs
- ChromaDB vector index
- Retriever: 5 passages per subject

### P2 – Bastien MORICONI | Preferences, Personas and Memory
- Free-text constraints and validation
- 5 personas with deterministic matching
- Local student memory

### P3 – Chloé DESVIGNES | Planning Engine
- Free slot identification (exams, .ics)
- Task decomposition
- Tree of Thoughts
- Constraint management and scoring

### P4 – Kenza MOUKTABIL | Agent and Integration
- ReAct agent and tool calling
- LangGraph and human approval
- Streamlit user interface
- .ics export and testing

