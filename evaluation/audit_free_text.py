"""Audit de la compréhension du texte libre par l'agent (extract_preferences).

À lancer sur une machine où Ollama tourne :

    python -m evaluation.audit_free_text                    # modèle de src/config.py
    python -m evaluation.audit_free_text --model qwen2.5:7b
    python -m evaluation.audit_free_text --cases Q01 Q32     # quelques cas seulement
    python -m evaluation.audit_free_text --runs 3            # stabilité (3 passages par cas)
    python -m evaluation.audit_free_text --holdout           # jeu de validation (25 phrases jamais vues)

Pour chaque cas de evaluation/free_text_cases.json, on compare ce que l'agent a
compris avec ce qu'il aurait dû comprendre :
- plages bloquées : comparées minute par minute sur la période, dans la fenêtre
  de révision (une plage « trop large » ou « oubliée » se voit en minutes) ;
- moments préférés, matières difficiles ;
- question de clarification posée ou non.

Résultats : evaluation/results/free_text_audit_<modèle>_<date>.json et .md
"""

import argparse
import json
import statistics
import sys
import time as clock
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.schemas import StudentPreferences  # noqa: E402
from src.tools.calendar_tools import _expand_unavailability  # noqa: E402
from src.tools.preference_tools import extract_preferences  # noqa: E402

CASES_PATH = Path(__file__).with_name("free_text_cases.json")
RESULTS_DIR = Path(__file__).with_name("results")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

ERROR_LABELS = {
    "missed": "Contrainte oubliée (plage non bloquée)",
    "invented": "Contrainte inventée ou trop large (plage bloquée à tort)",
    "preferred": "Moment préféré mal compris",
    "difficult": "Matière difficile mal comprise",
    "useless_question": "Question de clarification inutile",
    "missing_question": "Question de clarification manquante",
    "crash": "Erreur d'exécution",
}


# ---------------------------------------------------------------------------
# Construction des préférences et des plages attendues
# ---------------------------------------------------------------------------

def _t(value: str) -> time:
    return datetime.strptime(value, "%H:%M").time()


def build_preferences(case: dict, defaults: dict) -> StudentPreferences:
    cfg = {**defaults, **{k: case[k] for k in ("start_date", "end_date") if k in case}}
    return StudentPreferences(
        selected_subjects=cfg["selected_subjects"],
        start_date=date.fromisoformat(cfg["start_date"]),
        end_date=date.fromisoformat(cfg["end_date"]),
        earliest_time=_t(cfg["earliest_time"]),
        latest_time=_t(cfg["latest_time"]),
        max_daily_hours=6,
    )


def _days(prefs: StudentPreferences):
    d = prefs.start_date
    while d <= prefs.end_date:
        yield d
        d += timedelta(days=1)


def _minutes(day: date, start: time, end: time, prefs: StudentPreferences) -> set[tuple[date, int]]:
    """Minutes d'une plage, ramenées à la fenêtre de révision de l'étudiant."""
    lo = max(start.hour * 60 + start.minute, prefs.earliest_time.hour * 60 + prefs.earliest_time.minute)
    hi = min(end.hour * 60 + end.minute if end != time.max else 24 * 60,
             prefs.latest_time.hour * 60 + prefs.latest_time.minute)
    return {(day, m) for m in range(lo, hi)}


def expected_busy(spec: list[dict], prefs: StudentPreferences) -> set[tuple[date, int]]:
    busy: set[tuple[date, int]] = set()
    for block in spec:
        days = block["days"]
        for day in _days(prefs):
            if days == "all" or WEEKDAYS[day.weekday()] in days or day.isoformat() in days:
                start = _t(block["start"]) if block.get("start") else time(0, 0)
                end = _t(block["end"]) if block.get("end") else time.max
                busy |= _minutes(day, start, end, prefs)
    return busy


def understood_busy(prefs_out: StudentPreferences) -> set[tuple[date, int]]:
    busy: set[tuple[date, int]] = set()
    for unav in prefs_out.unavailability:
        for start, end in _expand_unavailability(unav, prefs_out.start_date, prefs_out.end_date):
            cursor = start
            while cursor < end:   # découpe par jour
                day_end = datetime.combine(cursor.date() + timedelta(days=1), time.min, tzinfo=cursor.tzinfo)
                seg_end = min(end, day_end)
                busy |= _minutes(cursor.date(), cursor.time(),
                                 seg_end.time() if seg_end < day_end else time.max, prefs_out)
                cursor = seg_end
    return busy


# ---------------------------------------------------------------------------
# Comparaison
# ---------------------------------------------------------------------------

def compare(expect: dict, outcome: dict, prefs: StudentPreferences) -> dict:
    tol = expect.get("tolerance_min", 0)
    exp_busy = expected_busy(expect.get("busy", []), prefs)
    got_busy = outcome["busy"]
    missed, invented = len(exp_busy - got_busy), len(got_busy - exp_busy)

    exp_pref = set(expect.get("preferred", []))
    allowed_pref = exp_pref | set(expect.get("preferred_optional", []))
    got_pref = set(outcome["preferred"])

    errors = []
    if missed > tol:
        errors.append("missed")
    if invented > tol:
        errors.append("invented")
    if not (exp_pref <= got_pref <= allowed_pref):
        errors.append("preferred")
    if set(expect.get("difficult", [])) != set(outcome["difficult"]):
        errors.append("difficult")
    exp_q = expect.get("clarification", False)
    if outcome["questions"] and not exp_q:
        errors.append("useless_question")
    if exp_q and not outcome["questions"]:
        errors.append("missing_question")
    return {"errors": errors, "missed_min": missed, "invented_min": invented}


def run_case(case: dict, defaults: dict, subject_names: dict, llm) -> dict:
    prefs = build_preferences(case, defaults)
    started = clock.perf_counter()
    try:
        result = extract_preferences(case["text"], prefs, subject_names, llm=llm)
        out_prefs = result.preferences
        outcome = {
            "busy": understood_busy(out_prefs),
            "preferred": list(out_prefs.preferred_periods),
            "difficult": list(out_prefs.difficult_subjects),
            "questions": list(result.clarification_questions),
            "understood": list(result.understood),
            "unavailability": [u.model_dump(mode="json", exclude_defaults=True) for u in out_prefs.unavailability],
            "translation": list(result.translation),
            "rejected": list(result.rejected),
            "llm_constraints": result.llm_constraints,
            "rule_constraints": result.rule_constraints,
        }
    except Exception as exc:   # le banc doit continuer même si un cas plante
        return {"id": case["id"], "passed": False, "errors": ["crash"], "detail": repr(exc),
                "seconds": round(clock.perf_counter() - started, 2)}
    seconds = round(clock.perf_counter() - started, 2)

    alternatives = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    verdicts = [compare(alt, outcome, prefs) for alt in alternatives]
    best = min(verdicts, key=lambda v: (len(v["errors"]), v["missed_min"] + v["invented_min"]))
    return {
        "id": case["id"], "passed": not best["errors"], "errors": best["errors"],
        "missed_min": best["missed_min"], "invented_min": best["invented_min"], "seconds": seconds,
        "understood": outcome["understood"], "questions": outcome["questions"],
        "preferred": outcome["preferred"], "difficult": outcome["difficult"],
        "unavailability": outcome["unavailability"],
        "translation": outcome["translation"], "rejected": outcome["rejected"],
        "llm_constraints": outcome["llm_constraints"], "rule_constraints": outcome["rule_constraints"],
    }


# ---------------------------------------------------------------------------
# Rapport
# ---------------------------------------------------------------------------

def write_report(cases: list[dict], runs: list[list[dict]], model: str, out_base: Path) -> dict:
    by_id = {c["id"]: c for c in cases}
    flat = [r for run in runs for r in run]
    n = len(flat)
    passed = sum(r["passed"] for r in flat)
    per_cat = defaultdict(lambda: [0, 0])
    errors = Counter()
    for r in flat:
        cat = by_id[r["id"]]["category"]
        per_cat[cat][0] += r["passed"]
        per_cat[cat][1] += 1
        errors.update(set(r["errors"]))
    unstable = []
    if len(runs) > 1:
        for cid in by_id:
            outcomes = {r["passed"] for run in runs for r in run if r["id"] == cid}
            if len(outcomes) > 1:
                unstable.append(cid)
    latencies = [r["seconds"] for r in flat if "seconds" in r]
    llm_c = sum(r.get("llm_constraints", 0) for r in flat)
    rule_c = sum(r.get("rule_constraints", 0) for r in flat)
    rejected = sum(len(r.get("rejected", [])) for r in flat)
    accepted = sum(len(r.get("translation", [])) for r in flat)

    summary = {
        "model": model, "date": datetime.now().isoformat(timespec="seconds"),
        "cases": len(cases), "runs": len(runs), "evaluations": n,
        "success_rate": round(passed / n, 3) if n else 0.0,
        "per_category": {k: round(v[0] / v[1], 3) for k, v in sorted(per_cat.items())},
        "errors": {ERROR_LABELS[k]: v for k, v in errors.most_common()},
        "invented_rate": round(errors["invented"] / n, 3) if n else 0.0,
        "useless_question_rate": round(errors["useless_question"] / n, 3) if n else 0.0,
        "unstable_cases": unstable,
        "provenance": {"llm_constraints": llm_c, "rule_constraints": rule_c,
                       "llm_share": round(llm_c / (llm_c + rule_c), 3) if llm_c + rule_c else None,
                       "translations_accepted": accepted, "translations_rejected": rejected},
        "latency_s": {"mean": round(statistics.mean(latencies), 2) if latencies else None,
                      "max": max(latencies) if latencies else None},
    }
    out_base.with_suffix(".json").write_text(
        json.dumps({"summary": summary, "runs": runs}, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Audit du texte libre — {model}", "",
        f"{summary['date']} · {len(cases)} cas · {len(runs)} passage(s)", "",
        f"**Taux de réussite : {passed}/{n} ({summary['success_rate']:.0%})**", "",
        f"- Contraintes inventées ou trop larges : {summary['invented_rate']:.0%} des cas",
        f"- Questions de clarification inutiles : {summary['useless_question_rate']:.0%} des cas",
        f"- Latence moyenne : {summary['latency_s']['mean']} s (max {summary['latency_s']['max']} s)", "",
        "## Provenance des contraintes", "",
        f"- Apportées par la traduction du LLM : {llm_c}",
        f"- Ajoutées par le filet des règles : {rule_c}",
        f"- Part du LLM : {summary['provenance']['llm_share']:.0%}" if summary['provenance']['llm_share'] is not None
        else "- Part du LLM : (aucune contrainte)",
        f"- Phrases traduites acceptées / rejetées : {accepted} / {rejected}", "",
        "## Par catégorie", "", "| Catégorie | Réussite |", "|---|---:|",
        *[f"| {k} | {v:.0%} |" for k, v in summary["per_category"].items()], "",
        "## Types d'erreurs", "", "| Erreur | Nombre de cas |", "|---|---:|",
        *[f"| {k} | {v} |" for k, v in summary["errors"].items()], "",
    ]
    if unstable:
        lines += ["## Cas instables (résultat différent selon le passage)", "", ", ".join(unstable), ""]
    lines += ["## Détail des échecs", ""]
    for r in runs[0]:
        if r["passed"]:
            continue
        case = by_id[r["id"]]
        lines += [f"### {r['id']} — {case['category']}", "", f"> {case['text'] or '(texte vide)'}", "",
                  f"- Erreurs : {', '.join(ERROR_LABELS[e] for e in r['errors'])}"]
        if "detail" in r:
            lines.append(f"- Détail : `{r['detail']}`")
        else:
            lines += [f"- Minutes oubliées / inventées : {r['missed_min']} / {r['invented_min']}",
                      f"- Compris : {'; '.join(r['understood']) or '(rien)'}",
                      f"- Questions posées : {'; '.join(r['questions']) or '(aucune)'}",
                      f"- Matières difficiles : {r['difficult']} · moments préférés : {r['preferred']}",
                      f"- Traduction acceptée : {'; '.join(r.get('translation', [])) or '(aucune)'}",
                      f"- Traduction rejetée : {'; '.join(r.get('rejected', [])) or '(aucune)'}"]
        lines.append("")
    caught = [(r["id"], x) for r in runs[0] for x in r.get("rejected", [])]
    if caught:
        lines += ["## Traductions rejetées par la vérification (tous cas)", ""]
        lines += [f"- {cid} : {x}" for cid, x in caught]
        lines.append("")
    out_base.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Audit de la compréhension du texte libre")
    parser.add_argument("--model", help="modèle Ollama (par défaut : OLLAMA_PREFERENCES_MODEL de src/config.py)")
    parser.add_argument("--runs", type=int, default=1, help="nombre de passages par cas")
    parser.add_argument("--cases", nargs="*", help="identifiants des cas à lancer (par défaut : tous)")
    parser.add_argument("--holdout", action="store_true", help="utiliser le jeu de validation free_text_holdout.json")
    args = parser.parse_args(argv)

    from langchain_ollama import ChatOllama
    from src.config import OLLAMA_BASE_URL, OLLAMA_PREFERENCES_MODEL

    model = args.model or OLLAMA_PREFERENCES_MODEL
    llm = ChatOllama(model=model, base_url=OLLAMA_BASE_URL, temperature=0)

    cases_path = CASES_PATH.with_name("free_text_holdout.json") if args.holdout else CASES_PATH
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = [c for c in data["cases"] if not args.cases or c["id"] in args.cases]
    runs = []
    for run_index in range(args.runs):
        results = []
        for case in cases:
            result = run_case(case, data["defaults"], data["subject_names"], llm)
            status = "OK " if result["passed"] else "ÉCHEC"
            print(f"[{run_index + 1}/{args.runs}] {case['id']} {status} {result['seconds']:>5}s  {', '.join(result['errors'])}")
            results.append(result)
        runs.append(results)

    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    suffix = "_holdout" if args.holdout else ""
    out = RESULTS_DIR / f"free_text_audit_{model.replace(':', '-')}{suffix}_{stamp}"
    summary = write_report(cases, runs, model, out)
    print(f"\nTaux de réussite : {summary['success_rate']:.0%} — rapport : {out.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
