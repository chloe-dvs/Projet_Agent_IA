# Compte rendu d'évaluation — Course Planning Tutor (GRP04)

2026-12-08T16:45 · modèle `mistral:latest` · 30 étudiants synthétiques · graine 42 · durée de l'audit 16.7 min

## 1. Résumé

| Indicateur | Mesure | Cible | |
|---|---:|---:|:-:|
| Plannings sans aucune violation de contrainte dure | 100% | 100% | ✅ |
| Scénarios entièrement réussis | 80% | 90% | ❌ |
| Textes libres correctement compris | 100% | 85% | ✅ |
| Persona conforme au profil de travail | 100% | 90% | ✅ |
| Tâches de révision planifiées (couverture moyenne) | 90% | 80% | ✅ |
| Agent : appel autonome des 2 outils, dans l'ordre | 100% | 100% | ✅ |
| Validation humaine : pause atteinte, aucune écriture avant accord | 100% | 100% | ✅ |

Temps moyen pour produire un planning : **33.3 s** (médiane 33.2 s, 90 % des étudiants en moins de 43.2 s).

## 2. Protocole

- **Jeu de test** : 30 étudiants synthétiques, générés de façon reproductible (`python -m evaluation.audit_full --n 30 --seed 42`). Chacun a des réponses **cohérentes** avec un profil de travail (deadline, amélioration, structuré, flexible, équilibré) : habitudes, durée de séance, alternance des matières, matières difficiles, texte libre.
- **Diversité** : S10 : 5, S9 : 12, S8 : 13 · modes d'emploi du temps : complete_ics 8, academic_ics 8, personal_ics 7, table_only 7 · 24 textes libres · 51 examens.
- **Chemin testé** : celui de l'application (formulaire → texte libre → persona → graphe LangGraph → agent Mistral avec ses outils → pause de validation). Le script n'approuve jamais.
- **Contrôle indépendant** : chaque planning est vérifié contre la **vérité terrain** de l'étudiant (cours, activités, contraintes du texte libre, examens), et non contre ce que l'agent a compris. Une erreur de compréhension se traduit donc en violation mesurée.

## 3. Exigences du projet et preuves

| Exigence (kick-off) | Comment c'est vérifié | Résultat |
|---|---|---|
| Jeu de test ≥ 10 scénarios avec résultats attendus | 30 étudiants + 70 phrases (audit texte libre) | ✅ |
| Au moins une métrique mesurée | taux de respect des contraintes, réussite, couverture, latence | ✅ |
| Outil au-delà du RAG, appelé par l'agent | trace des appels : `retrieve_academic_context` puis `generate_study_schedule` | 100% des étudiants |
| RAG sur les syllabus | passages ChromaDB récupérés | 100% des étudiants |
| Contrôle explicite (LangGraph) | graphe generate → review (interrupt) → save | ✅ |
| Validation humaine avant écriture | pause atteinte, aucun fichier écrit sans accord | 100% |
| Observabilité | traces d'outils, étapes chronométrées, ce rapport | ✅ |

## 4. Précision

### 4.1 Contraintes dures

- Plannings générés : 100% · sans aucune violation : **100%**
- Accord entre le validateur interne de l'agent et ce contrôle indépendant : 100%

Aucune violation relevée.

### 4.2 Compréhension du formulaire

- Texte libre compris (aucune séance posée sur une contrainte du texte, préférences et matières retrouvées, pas de question inutile) : **100%**
- Contraintes du texte libre apportées par la traduction du LLM : 0 · complétées par les règles : 153 (part du LLM : 0%)
- Persona conforme au profil de travail : **100%**

### 4.3 Pertinence du planning

- Couverture moyenne (tâches planifiées / tâches demandées) : **90%**
- Matières difficiles : temps moyen par matière difficile ÷ temps par matière normale = **2.84** en moyenne (attendu > 1, sur 15 étudiants)
- Urgence (« je préfère travailler au plus proche d'un examen ») — jours moyens entre une séance et son examen : réponse 2 : 4.66 j, réponse 3 : 3.73 j, réponse 5 : 1.97 j (attendu : plus la réponse est haute, plus c'est proche)
- Moments préférés : part du temps dans le moment choisi = 82% contre 39% sans préférence
- « Une seule matière par jour » : jours à plusieurs matières = 20% contre 49% pour ceux qui alternent

## 5. Performance

| Étape | Moyenne (s) | Médiane (s) | 90e centile (s) |
|---|---:|---:|---:|
| Lecture du texte libre (Mistral) | 2.7 | 3.0 | 3.3 |
| Agent + recherche ChromaDB | 3.8 | 3.4 | 3.6 |
| Découpage en tâches (Mistral) | 26.7 | 26.4 | 36.5 |
| Tree of Thoughts + validation | 0.1 | 0.1 | 0.2 |
| Graphe complet | 30.7 | 30.3 | 40.2 |
| Total par étudiant | 33.3 | 33.2 | 43.2 |

## 6. Échecs détaillés

- **audit_05** (balanced, complete_ics) : couverture 44%
- **audit_07** (improvement, personal_ics) : couverture 71%
- **audit_14** (flexible, academic_ics) : couverture 58%
- **audit_19** (flexible, personal_ics) : couverture 68%
- **audit_20** (balanced, table_only) : couverture 75%
- **audit_24** (flexible, table_only) : couverture 65%

## 7. Limites

- Étudiants **synthétiques** : cohérents et variés, mais écrits par l'équipe ; un test avec de vrais étudiants reste nécessaire.
- Le persona attendu découle du profil de travail utilisé pour générer les réponses : la mesure vérifie la cohérence du matching, pas sa validité psychologique.
- Les métriques pédagogiques (objectifs atteints, satisfaction, notes) ne sont pas mesurables avant usage réel.
- Les temps dépendent de la machine qui fait tourner Mistral (PC de test, Mistral).
- En mode `--fast`, le découpage sans LLM crée une tâche par matière : la répartition du temps entre matières difficiles et normales n'y est pas significative.

## 8. Reproduire

```bash
python -m evaluation.audit_full --n 30 --seed 42
```
