"""Le script d'audit complet fonctionne (mode simulé) et son contrôleur détecte les fautes."""
import copy
import json
from datetime import timedelta

from evaluation.audit_full import Block, Student, evaluate, main, truth_intervals


def _load(run_dir, student_id):
    students = {s["id"]: s for s in json.loads((run_dir / "students.json").read_text(encoding="utf-8"))}
    data = dict(students[student_id])
    for key in ("academic_blocks", "personal_blocks", "text_blocks"):
        data[key] = [Block(**b) for b in data[key]]
    result = json.loads((run_dir / "students" / f"{student_id}.json").read_text(encoding="utf-8"))
    return Student(**data), result


def test_offline_audit_runs_and_detects_violations(tmp_path):
    run_dir = tmp_path / "audit"
    assert main(["--offline", "--n", "20", "--out", str(run_dir)]) == 0
    aggregate = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))["aggregate"]
    assert aggregate["n"] == 20 and aggregate["generated"] == 1.0
    assert (run_dir / "compte_rendu.md").read_text(encoding="utf-8").count("SIMULATION") == 1

    student, result = _load(run_dir, "audit_01")
    assert evaluate(student, result)["violations"] == {}
    course = next(b for b in truth_intervals(student) if b[2] in ("academic", "personal"))
    faulty = copy.deepcopy(result)
    faulty["schedule"]["sessions"].append({"subject_id": student.subjects[0], "start": course[0].isoformat(),
                                           "end": (course[0] + timedelta(hours=1)).isoformat()})
    checks = evaluate(student, faulty)
    assert checks["violations"] and not checks["success"]
