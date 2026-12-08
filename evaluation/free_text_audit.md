# Audit de la compréhension du texte libre

## Ce qu'on mesure

Le formulaire contient un champ de texte libre, par exemple : « je ne travaille
pas entre midi et deux, j'ai du mal en analyse multicritère ». L'agent doit en
tirer des contraintes exactes. Une erreur ici a un effet direct sur le
planning :
- une plage **oubliée**, et l'agent place une révision pendant le sport ;
- une plage **trop large** (« tout l'après-midi » au lieu de 12 h 30–14 h 15),
  et le planning perd des créneaux sans raison.

**Jeu de test** : `free_text_cases.json`, 45 phrases réparties en 13 catégories
(plages quotidiennes, jours ponctuels, rythme hebdomadaire, moments préférés ou
refusés, matières difficiles, combinaisons, vraies ambiguïtés, pièges de
négation, langage familier, tentative de manipulation du prompt…). Chaque
phrase est associée au résultat attendu.

**Jeu de validation** : `free_text_holdout.json`, 25 phrases écrites après la
mise au point des règles, avec d'autres tournures.

**Notation** (`audit_free_text.py`) : les plages bloquées sont comparées **minute
par minute** sur la semaine, dans la fenêtre de révision. On compare aussi les
moments préférés, les matières difficiles et la présence d'une question de
clarification. Chaque erreur est classée : contrainte oubliée, contrainte
inventée ou trop large, question inutile, question manquante, moment ou matière
mal compris. Le rapport indique aussi la **provenance** de chaque contrainte
(traduction du LLM ou filet des règles), ainsi que les traductions rejetées
avec leur motif.

## Architecture retenue : le LLM traduit, le code vérifie et applique

```
message de l'étudiant ──► LLM traducteur ──► phrases en langage contrôlé
                                               │  « indisponible tous les jours de 12h30 à 14h15 »
                                               ▼
                         vérification contre le message (preuves)
                         • jours, nombres, moments, matières présents dans le message
                         • sens respecté : pas d'« indisponible » pour une simple préférence,
                           pas de matière « difficile » que l'étudiant dit maîtriser,
                           pas d'indisponibilité un jour déclaré disponible
                         • pas plus large que ce que le message dit précisément
                                               │
                                               ▼
                         règles : appliquent les phrases acceptées
                         + relisent le message pour compléter ce que le LLM a oublié
                                               │
                                               ▼
                         contraintes (avec provenance) ──► planning
```

**Pourquoi ce choix.** Les mesures de la v1 l'ont imposé : laissé seul, le LLM
comprenait 20 % (qwen2.5:3b) puis 49 % (Mistral) des phrases. Il recopiait les
exemples du prompt, inversait les négations, obéissait aux injections et
élargissait les plages horaires. Une contrainte fausse modifie directement
l'agenda de l'étudiant. Le LLM garde donc ce qu'il fait le mieux, **comprendre le
langage** (« jsuis pas la vendredi soir », « kiné de 14 h à 16 h », « entre midi
et deux »), et le code ce qu'il fait le mieux, **vérifier et appliquer
exactement**.

**Conséquences, à assumer.**
- Le LLM ne peut rien ajouter que le message ne prouve : il ne peut pas deviner
  une intention implicite.
- Les règles et les vérifications sont écrites pour le français courant : une
  tournure très inhabituelle dépend du LLM seul, et peut être rejetée à tort
  (traduction juste mais non « prouvée »).
- Si Ollama est indisponible, les règles seules s'appliquent (dégradation
  maîtrisée, sans blocage).

## Résultats

| Version | Traducteur | Jeu de test (45) | Jeu de validation (25) |
|---|---|---:|---:|
| v1 — LLM seul | qwen2.5:3b | **20 %** | — |
| v1 — LLM seul | mistral:latest (7B) | **49 %** | — |
| v2 — règles seules, avant les dernières corrections | aucun | 100 %¹ | **68 %**² |
| v3 — traduction de référence, **sans** filet des règles | simulé, correct | 100 % | 100 % |
| v3 — erreurs observées de qwen et Mistral + vérification + filet | simulé, mauvais | 100 % | — |
| v3 — traductions aléatoires + vérification + filet | simulé, bruyant | 100 % | 100 % |
| v3 — complet | **mistral:latest** | *à mesurer* | *à mesurer* |

1. Règles écrites en connaissant ces phrases : ce chiffre ne mesure pas la généralisation.
2. **Mesure honnête de généralisation** des règles : phrases jamais vues, règles
   non retouchées. Les échecs ont ensuite servi à corriger des principes généraux,
   si bien que le jeu de validation a été consulté depuis.

Les lignes « simulé » se rejouent avec `python -m pytest -q tests/test_free_text_audit.py`.
Elles montrent que le chemin du LLM fonctionne seul (traduction correcte, sans
filet : 70/70, toutes les contraintes viennent du LLM) et que les erreurs
réellement observées sont rattrapées. La ligne Mistral se mesure sur une
machine avec Ollama.

## Reproduire

```bash
python -m evaluation.audit_free_text                  # jeu de test, modèle du .env
python -m evaluation.audit_free_text --holdout        # jeu de validation
python -m evaluation.audit_free_text --model qwen2.5:3b
python -m pytest -q tests/test_free_text_audit.py     # version simulée, hors ligne
```
