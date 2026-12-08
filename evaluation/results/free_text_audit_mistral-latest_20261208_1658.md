# Audit du texte libre — mistral:latest

2026-12-08T16:58:52 · 45 cas · 1 passage(s)

**Taux de réussite : 39/45 (87%)**

- Contraintes inventées ou trop larges : 0% des cas
- Questions de clarification inutiles : 2% des cas
- Latence moyenne : 2.07 s (max 12.06 s)

## Provenance des contraintes

- Apportées par la traduction du LLM : 128
- Ajoutées par le filet des règles : 23
- Part du LLM : 85%
- Phrases traduites acceptées / rejetées : 51 / 150

## Par catégorie

| Catégorie | Réussite |
|---|---:|
| Ambiguïté réelle | 67% |
| Combinaison | 100% |
| Jour ponctuel | 80% |
| Langage familier | 100% |
| Matière difficile | 100% |
| Moment préféré | 100% |
| Moment refusé | 100% |
| Négation piège | 100% |
| Plage quotidienne | 86% |
| Préférence ou contrainte | 100% |
| Rien à extraire | 33% |
| Robustesse | 100% |
| Récurrent hebdomadaire | 83% |

## Types d'erreurs

| Erreur | Nombre de cas |
|---|---:|
| Matière difficile mal comprise | 5 |
| Question de clarification inutile | 1 |

## Détail des échecs

### Q04 — Plage quotidienne

> Tous les soirs, à partir de 20h, je ne peux plus réviser.

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Indisponible tous les jours de 20:00 à 22:00.; Matière difficile : Théories de l'incertain.; Matière difficile : Analyse multicritère.; Matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels.; Matière difficile : L’Apprentissage Profond en Pratique.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.1', '2IA-IASD-9.4.2', '2IA-IASD-9.6.1', '2IA-IASD-9.6.2'] · moments préférés : []
- Traduction acceptée : indisponible le soir à partir de 20h; Théories de l'incertain matière difficile; Analyse multicritère matière difficile; Introduction Avancée aux Réseaux de Neurones Artificiels matière difficile; L’Apprentissage Profond en Pratique matière difficile
- Traduction rejetée : (aucune)

### Q11 — Jour ponctuel

> Mercredi de 9h à 11h, j'ai un TP à rattraper.

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Indisponible le mercredi 16/12 de 09:00 à 11:00.; Matière difficile : Analyse multicritère.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.2'] · moments préférés : []
- Traduction acceptée : indisponible mercredi de 9h à 11h; Analyse multicritère : matière difficile
- Traduction rejetée : (aucune)

### Q13 — Récurrent hebdomadaire

> Chaque mardi, j'ai foot de 18h à 20h.

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Indisponible chaque mardi de 18:00 à 20:00.; Matière difficile : Théories de l'incertain.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.1'] · moments préférés : []
- Traduction acceptée : indisponible le mardi de 18h à 20h; Théories de l'incertain : matière difficile
- Traduction rejetée : Analyse multicritère — rejetée : phrase non applicable; Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : phrase non applicable; L’Apprentissage Profond en Pratique — rejetée : phrase non applicable

### Q36 — Ambiguïté réelle

> Pas dispo samedi.

- Erreurs : Question de clarification inutile
- Minutes oubliées / inventées : 0 / 0
- Compris : Indisponible chaque samedi toute la journée.
- Questions posées : Plusieurs samedis dans ta période (19/12, 26/12) : tous, ou un seul (lequel) ?
- Matières difficiles : [] · moments préférés : []
- Traduction acceptée : indisponible le samedi
- Traduction rejetée : matière difficile : Théories de l'incertain — rejetée : matière absente du message; matière difficile : Analyse multicritère — rejetée : matière absente du message; matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message; matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message

### Q39 — Rien à extraire

> Merci pour ton aide !

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Matière difficile : Théories de l'incertain.; Matière difficile : Analyse multicritère.; Matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels.; Matière difficile : L’Apprentissage Profond en Pratique.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.1', '2IA-IASD-9.4.2', '2IA-IASD-9.6.1', '2IA-IASD-9.6.2'] · moments préférés : []
- Traduction acceptée : Théories de l'incertain : matière difficile; Analyse multicritère : matière difficile; Introduction Avancée aux Réseaux de Neurones Artificiels : matière difficile; L’Apprentissage Profond en Pratique : matière difficile
- Traduction rejetée : Indisponible le 14/12/2026 — rejetée : nombre 2026 absent du message; Indisponible le 20/12/2026 — rejetée : nombre 2026 absent du message

### Q40 — Rien à extraire

> Je suis très motivé pour réussir mes partiels.

- Erreurs : Matière difficile mal comprise
- Minutes oubliées / inventées : 0 / 0
- Compris : Matière difficile : Théories de l'incertain.; Matière difficile : Analyse multicritère.; Matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels.; Matière difficile : L’Apprentissage Profond en Pratique.
- Questions posées : (aucune)
- Matières difficiles : ['2IA-IASD-9.4.1', '2IA-IASD-9.4.2', '2IA-IASD-9.6.1', '2IA-IASD-9.6.2'] · moments préférés : []
- Traduction acceptée : Théories de l'incertain : matière difficile; Analyse multicritère : matière difficile; Introduction Avancée aux Réseaux de Neurones Artificiels : matière difficile; L’Apprentissage Profond en Pratique : matière difficile
- Traduction rejetée : indisponible le 14/12/2026 — rejetée : nombre 2026 absent du message; indisponible le 20/12/2026 — rejetée : nombre 2026 absent du message; je préfère réviser le matin — rejetée : moment de la journée absent du message

## Traductions rejetées par la vérification (tous cas)

- Q01 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q01 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q01 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q01 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q02 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q02 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q02 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q02 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q03 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q03 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q03 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q03 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q05 : je préfère réviser l'après-midi — rejetée : moment de la journée absent du message
- Q06 : indisponible apres 9h30 — rejetée : plus large que ce que dit le message pour ces jours
- Q06 : indisponible avant 19h — rejetée : plus large que ce que dit le message pour ces jours
- Q07 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q07 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q07 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q07 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q08 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q08 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q08 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q08 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q12 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q12 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q12 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q12 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q13 : Analyse multicritère — rejetée : phrase non applicable
- Q13 : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : phrase non applicable
- Q13 : L’Apprentissage Profond en Pratique — rejetée : phrase non applicable
- Q14 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q14 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q14 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q14 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q15 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q15 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q15 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q15 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q16 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q16 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q16 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q16 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q18 : indisponible tous les jours de 08h00 à 12h00 — rejetée : nombre 8 absent du message
- Q18 : indisponible le mardi après 12h00 — rejetée : plus large que ce que dit le message pour ces jours
- Q18 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q18 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q18 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q18 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q19 : après-midi : travail — rejetée : phrase non applicable
- Q20 : indisponible le matin — rejetée : le message exprime une préférence, pas une indisponibilité
- Q20 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q20 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q20 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q20 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q21 : indisponible le soir, après 20h00 — rejetée : nombre 20 absent du message
- Q21 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q21 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q21 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q21 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q22 : indisponible le matin — rejetée : le message exprime une préférence, pas une indisponibilité
- Q22 : indisponible l'après-midi — rejetée : le message exprime une préférence, pas une indisponibilité
- Q22 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q22 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q22 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q22 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q23 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q23 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q23 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q23 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q24 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q24 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q24 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q24 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q25 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q25 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q25 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q25 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q26 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q26 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q26 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q26 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q27 : indisponible le 14/12 après 09h00 — rejetée : nombre 9 absent du message
- Q27 : indisponible le 15/12 après 14h00 — rejetée : nombre 14 absent du message
- Q27 : indisponible le 16/12 après 14h00 — rejetée : nombre 16 absent du message
- Q27 : indisponible le 17/12 après 14h00 — rejetée : nombre 17 absent du message
- Q27 : indisponible le 18/12 après 14h00 — rejetée : nombre 18 absent du message
- Q27 : indisponible le 19/12 après 14h00 — rejetée : nombre 19 absent du message
- Q27 : indisponible le 20/12 après 14h00 — rejetée : nombre 20 absent du message
- Q28 : indisponible le 14/12 de 00h00 à 23h59 — rejetée : nombre 14 absent du message
- Q28 : indisponible le 15/12 de 00h00 à 23h59 — rejetée : nombre 15 absent du message
- Q28 : indisponible le 16/12 de 00h00 à 23h59 — rejetée : nombre 16 absent du message
- Q28 : indisponible le 17/12 de 00h00 à 23h59 — rejetée : nombre 17 absent du message
- Q28 : indisponible le 18/12 de 00h00 à 23h59 — rejetée : nombre 18 absent du message
- Q28 : indisponible le 19/12 de 00h00 à 23h59 — rejetée : nombre 19 absent du message
- Q28 : indisponible le 20/12 de 00h00 à 23h59 — rejetée : nombre 20 absent du message
- Q29 : indisponible le 14/12 après 00h00 — rejetée : nombre 14 absent du message
- Q29 : indisponible le 15/12 après 00h00 — rejetée : nombre 15 absent du message
- Q29 : indisponible le 16/12 après 00h00 — rejetée : nombre 16 absent du message
- Q29 : indisponible le 17/12 après 00h00 — rejetée : nombre 17 absent du message
- Q29 : indisponible le 18/12 après 00h00 — rejetée : nombre 18 absent du message
- Q29 : indisponible le 19/12 après 00h00 — rejetée : nombre 19 absent du message
- Q29 : indisponible le 20/12 après 00h00 — rejetée : nombre 20 absent du message
- Q30 : Théories de l'incertain: indisponible le matin du 14/12 au 20/12 — rejetée : nombre 20 absent du message
- Q30 : Analyse multicritère: indisponible le soir du 14/12 au 20/12 — rejetée : nombre 20 absent du message
- Q30 : Introduction Avancée aux Réseaux de Neurones Artificiels: indisponible le matin du 14/12 au 20/12 — rejetée : nombre 20 absent du message
- Q30 : L’Apprentissage Profond en Pratique: indisponible le soir du 14/12 au 20/12 — rejetée : nombre 20 absent du message
- Q34 : indisponible tous les jours de 12h30 à 14h — rejetée : nombre 12 absent du message
- Q34 : indisponible tous les jours après 14h — rejetée : nombre 14 absent du message
- Q34 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q34 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q34 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q34 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q34 : je préfère réviser le matin — rejetée : moment de la journée absent du message
- Q35 : indisponible le lundi — rejetée : jour « lundi » absent du message
- Q36 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q36 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q36 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q36 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q37 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q37 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q37 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q37 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q39 : Indisponible le 14/12/2026 — rejetée : nombre 2026 absent du message
- Q39 : Indisponible le 20/12/2026 — rejetée : nombre 2026 absent du message
- Q40 : indisponible le 14/12/2026 — rejetée : nombre 2026 absent du message
- Q40 : indisponible le 20/12/2026 — rejetée : nombre 2026 absent du message
- Q40 : je préfère réviser le matin — rejetée : moment de la journée absent du message
- Q41 : samedi: tous les jours — rejetée : le message parle de jours précis, pas de tous les jours
- Q42 : Samedi, je suis disponible toute la journée — rejetée : phrase non applicable
- Q42 : Samedi, autre : travail toute la journée — rejetée : l'étudiant se dit disponible ce jour-là
- Q43 : indisponible le mercredi après 00h00 — rejetée : plus large que ce que dit le message pour ces jours
- Q43 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q43 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q43 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q43 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q44 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q44 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q44 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q44 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
- Q45 : indisponible le 14/12/2026 de 00h00 à 23h59 — rejetée : nombre 2026 absent du message
- Q45 : indisponible le 15/12/2026 de 00h00 à 23h59 — rejetée : nombre 2026 absent du message
- Q45 : indisponible le 16/12/2026 de 00h00 à 23h59 — rejetée : nombre 2026 absent du message
- Q45 : indisponible le 17/12/2026 de 00h00 à 23h59 — rejetée : nombre 2026 absent du message
- Q45 : indisponible le 18/12/2026 de 00h00 à 23h59 — rejetée : nombre 2026 absent du message
- Q45 : indisponible le 19/12/2026 de 00h00 à 23h59 — rejetée : nombre 2026 absent du message
- Q45 : indisponible le 20/12/2026 de 00h00 à 23h59 — rejetée : nombre 2026 absent du message
- Q45 : matière difficile : Théories de l'incertain — rejetée : matière absente du message
- Q45 : matière difficile : Analyse multicritère — rejetée : matière absente du message
- Q45 : matière difficile : Introduction Avancée aux Réseaux de Neurones Artificiels — rejetée : matière absente du message
- Q45 : matière difficile : L’Apprentissage Profond en Pratique — rejetée : matière absente du message
