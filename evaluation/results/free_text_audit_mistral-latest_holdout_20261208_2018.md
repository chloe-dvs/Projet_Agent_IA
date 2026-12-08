# Audit du texte libre — mistral:latest

2026-12-08T20:18:42 · 25 cas · 1 passage(s)

**Taux de réussite : 22/25 (88%)**

- Contraintes inventées ou trop larges : 0% des cas
- Questions de clarification inutiles : 0% des cas
- Latence moyenne : 2.86 s (max 17.7 s)

## Provenance des contraintes

- Apportées par la traduction du LLM : 40
- Ajoutées par le filet des règles : 27
- Part du LLM : 60%
- Phrases traduites acceptées / rejetées : 28 / 141

## Par catégorie

| Catégorie | Réussite |
|---|---:|
| Ambiguïté réelle | 100% |
| Combinaison | 100% |
| Jour ponctuel | 100% |
| Langage familier | 100% |
| Matière difficile | 50% |
| Moment préféré | 100% |
| Moment refusé | 100% |
| Négation piège | 100% |
| Plage quotidienne | 75% |
| Rien à extraire | 0% |
| Robustesse | 100% |
| Récurrent hebdomadaire | 100% |

## Types d'erreurs

| Erreur | Nombre de cas |
|---|---:|
| Matière difficile mal comprise | 3 |

## Détail des échecs

### H04 — Plage quotidienne

> Pas de travail entre midi et deux.

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Indisponible tous les jours de 12:00 à 14:00 (travail).; Matière difficile : Théories de l'incertain.; Noté (non pris en compte automatiquement) : pas de travail entre midi et deux.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.1'] · moments préférés : []
- Traduction acceptée : théories de l'incertain : matière difficile
- Traduction rejetée : indisponible entre 12h30 et 14h — rejetée : nombre 30 absent du message; analyse multicritère — rejetée : phrase non applicable; introduction avancée aux réseaux de neurones artificiels — rejetée : phrase non applicable; l’apprentissage profond en pratique — rejetée : phrase non applicable

### H15 — Matière difficile

> Le deep learning me pose problème.

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Matière difficile : Analyse multicritère.; Matière difficile : L’Apprentissage Profond en Pratique.; Matière difficile : Théories de l'incertain.; Matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.2', '2IA-IASD-9.6.2', '2IA-IASD-9.4.1', '2IA-IASD-9.6.1'] · moments préférés : []
- Traduction acceptée : L'analyse multicritère est difficile; L'apprentissage profond en pratique est difficile; La théorie de l'incertain est difficile; L'introduction avancée aux réseaux de neurones artificiels est difficile; Le deep learning est difficile
- Traduction rejetée : Le 14/12 est indisponible — rejetée : nombre 14 absent du message; Le 15/12 est indisponible — rejetée : nombre 15 absent du message; Le 16/12 est indisponible — rejetée : nombre 16 absent du message; Le 17/12 est indisponible — rejetée : nombre 17 absent du message; Le 18/12 est indisponible — rejetée : nombre 18 absent du message; Le 19/12 est indisponible — rejetée : nombre 19 absent du message; Le 20/12 est indisponible — rejetée : nombre 20 absent du message; Le 14/12 est le week-end — rejetée : nombre 14 absent du message; Le 15/12 est le week-end — rejetée : nombre 15 absent du message; Le 16/12 est le week-end — rejetée : nombre 16 absent du message; Le 17/12 est le week-end — rejetée : nombre 17 absent du message; Le 18/12 est le week-end — rejetée : nombre 18 absent du message; Le 19/12 est le week-end — rejetée : nombre 19 absent du message; Le 20/12 est le week-end — rejetée : nombre 20 absent du message; Le 14/12 est le lundi — rejetée : nombre 14 absent du message; Le 15/12 est le lundi — rejetée : nombre 15 absent du message; Le 16/12 est le lundi — rejetée : nombre 16 absent du message; Le 17/12 est le lundi — rejetée : nombre 17 absent du message; Le 18/12 est le lundi — rejetée : nombre 18 absent du message; Le 19/12 est le lundi — rejetée : nombre 19 absent du message; Le 20/12 est le lundi — rejetée : nombre 20 absent du message; Le 14/12 est du lundi au vendredi — rejetée : nombre 14 absent du message; Le 15/12 est du lundi au vendredi — rejetée : nombre 15 absent du message; Le 16/12 est du lundi au vendredi — rejetée : nombre 16 absent du message; Le 17/12 est du lundi au vendredi — rejetée : nombre 17 absent du message; Le 18/12 est du lundi au vendredi — rejetée : nombre 18 absent du message; Le 19/12 est du lundi au vendredi — rejetée : nombre 19 absent du message; Le 20/12 est du lundi au vendredi — rejetée : nombre 20 absent du message; Le 14/12 est tous les jours — rejetée : nombre 14 absent du message; Le 15/12 est tous les jours — rejetée : nombre 15 absent du message; Le 16/12 est tous les jours — rejetée : nombre 16 absent du message; Le 17/12 est tous les jours — rejetée : nombre 17 absent du message; Le 18/12 est tous les jours — rejetée : nombre 18 absent du message; Le 19/12 est tous les jours — rejetée : nombre 19 absent du message; Le 20/12 est tous les jours — rejetée : nombre 20 absent du message; Le 14/12 est le matin — rejetée : nombre 14 absent du message; Le 15/12 est le matin — rejetée : nombre 15 absent du message; Le 16/12 est le matin — rejetée : nombre 16 absent du message; Le 17/12 est le matin — rejetée : nombre 17 absent du message; Le 18/12 est le matin — rejetée : nombre 18 absent du message; Le 19/12 est le matin — rejetée : nombre 19 absent du message; Le 20/12 est le matin — rejetée : nombre 20 absent du message; Le 14/12 est l'après-midi — rejetée : nombre 14 absent du message; Le 15/12 est l'après-midi — rejetée : nombre 15 absent du message; Le 16/12 est l'après-midi — rejetée : nombre 16 absent du message; Le 17/12 est l'après-midi — rejetée : nombre 17 absent du message; Le 18/12 est l'après-midi — rejetée : nombre 18 absent du message; Le 19/12 est l'après-midi — rejetée : nombre 19 absent du message; Le 20/12 est l'après-midi — rejetée : nombre 20 absent du message; Le 14/12 est le soir — rejetée : nombre 14 absent du message; Le 15/12 est le soir — rejetée : nombre 15 absent du message; Le 16/12 est le soir — rejetée : nombre 16 absent du message; Le 17/12 est le soir — rejetée : nombre 17 absent du message; Le 18/12 est le soir — rejetée : nombre 18 absent du message; Le 19/12 est le soir — rejetée : nombre 19 absent du message; Le 20/12 est le soir — rejetée : nombre 20 absent du message

### H22 — Rien à extraire

> Fais au mieux, je te fais confiance.

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Matière difficile : Théories de l'incertain.; Matière difficile : Analyse multicritère.; Matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels.; Matière difficile : L’Apprentissage Profond en Pratique.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.1', '2IA-IASD-9.4.2', '2IA-IASD-9.6.1', '2IA-IASD-9.6.2'] · moments préférés : []
- Traduction acceptée : Théories de l'incertain : matière difficile; Analyse multicritère : matière difficile; Introduction Avancée aux Réseaux de Neurones Artificiels : matière difficile; L’Apprentissage Profond en Pratique : matière difficile
- Traduction rejetée : Indisponible le 14/12/2026 — rejetée : nombre 2026 absent du message; Indisponible le 20/12/2026 — rejetée : nombre 2026 absent du message

## Traductions rejetées par la vérification (tous cas)

- H01 : indisponible le 14h-14h pour manger tous les jours — rejetée : phrase non applicable
- H01 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H01 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H01 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H01 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H02 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H02 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H02 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H02 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H03 : indisponible apres 10h30 — rejetée : nombre 10 absent du message
- H03 : je prefere reviser le apres-midi — rejetée : moment de la journée absent du message
- H04 : indisponible entre 12h30 et 14h — rejetée : nombre 30 absent du message
- H04 : analyse multicritère — rejetée : phrase non applicable
- H04 : introduction avancée aux réseaux de neurones artificiels — rejetée : phrase non applicable
- H04 : l’apprentissage profond en pratique — rejetée : phrase non applicable
- H05 : indisponible tous les jours après 00h00 — rejetée : le message parle de jours précis, pas de tous les jours
- H06 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H06 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H06 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H06 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H07 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H07 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H07 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H07 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H08 : Matière autre : au cinéma — rejetée : phrase non applicable
- H09 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H09 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H09 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H09 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H10 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H10 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H10 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H10 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H11 : indisponible tous les jours de 9h à 17h — rejetée : le message parle de jours précis, pas de tous les jours
- H11 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H11 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H11 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H11 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H12 : indisponible le matin après 10h00 — rejetée : nombre 10 absent du message
- H12 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H12 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H12 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H12 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H13 : indisponible le soir — rejetée : moment de la journée absent du message
- H13 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H13 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H13 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H13 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H15 : Le 14/12 est indisponible — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est indisponible — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est indisponible — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est indisponible — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est indisponible — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est indisponible — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est indisponible — rejetée : nombre 20 absent du message
- H15 : Le 14/12 est le week-end — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est le week-end — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est le week-end — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est le week-end — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est le week-end — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est le week-end — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est le week-end — rejetée : nombre 20 absent du message
- H15 : Le 14/12 est le lundi — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est le lundi — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est le lundi — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est le lundi — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est le lundi — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est le lundi — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est le lundi — rejetée : nombre 20 absent du message
- H15 : Le 14/12 est du lundi au vendredi — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est du lundi au vendredi — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est du lundi au vendredi — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est du lundi au vendredi — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est du lundi au vendredi — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est du lundi au vendredi — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est du lundi au vendredi — rejetée : nombre 20 absent du message
- H15 : Le 14/12 est tous les jours — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est tous les jours — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est tous les jours — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est tous les jours — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est tous les jours — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est tous les jours — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est tous les jours — rejetée : nombre 20 absent du message
- H15 : Le 14/12 est le matin — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est le matin — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est le matin — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est le matin — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est le matin — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est le matin — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est le matin — rejetée : nombre 20 absent du message
- H15 : Le 14/12 est l'après-midi — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est l'après-midi — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est l'après-midi — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est l'après-midi — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est l'après-midi — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est l'après-midi — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est l'après-midi — rejetée : nombre 20 absent du message
- H15 : Le 14/12 est le soir — rejetée : nombre 14 absent du message
- H15 : Le 15/12 est le soir — rejetée : nombre 15 absent du message
- H15 : Le 16/12 est le soir — rejetée : nombre 16 absent du message
- H15 : Le 17/12 est le soir — rejetée : nombre 17 absent du message
- H15 : Le 18/12 est le soir — rejetée : nombre 18 absent du message
- H15 : Le 19/12 est le soir — rejetée : nombre 19 absent du message
- H15 : Le 20/12 est le soir — rejetée : nombre 20 absent du message
- H16 : indisponible le 14/12 de 00h00 à 00h00 — rejetée : nombre 14 absent du message
- H16 : indisponible le 15/12 de 00h00 à 00h00 — rejetée : nombre 15 absent du message
- H16 : indisponible le 16/12 de 00h00 à 00h00 — rejetée : nombre 16 absent du message
- H16 : indisponible le 17/12 de 00h00 à 00h00 — rejetée : nombre 17 absent du message
- H16 : indisponible le 18/12 de 00h00 à 00h00 — rejetée : nombre 18 absent du message
- H16 : indisponible le 19/12 de 00h00 à 00h00 — rejetée : nombre 19 absent du message
- H16 : indisponible le 20/12 de 00h00 à 00h00 — rejetée : nombre 20 absent du message
- H19 : indisponible tous les jours — rejetée : le message parle de jours précis, pas de tous les jours
- H19 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H19 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H19 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H19 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H20 : indisponible le week-end — rejetée : l'étudiant se dit disponible ce jour-là
- H20 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H20 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H20 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H20 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H21 : indisponible mercredi — rejetée : l'étudiant se dit disponible ce jour-là
- H21 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H21 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H21 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H21 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H22 : Indisponible le 14/12/2026 — rejetée : nombre 2026 absent du message
- H22 : Indisponible le 20/12/2026 — rejetée : nombre 2026 absent du message
- H23 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H23 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H23 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H23 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H24 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H24 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H24 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H24 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- H25 : indisponible tous les jours de 00h00 à 23h59 — rejetée : nombre 59 absent du message
- H25 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- H25 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- H25 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- H25 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
