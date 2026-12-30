#!/usr/bin/env python3
"""Valida que una feature en docs/specs/wip/<slug> esté 100% completa y opcionalmente la mueve a docs/specs/features/<slug>.

Uso:
    python .agents/skills/feature-specs/scripts/check_feature_ready.py <feature-slug> [--move]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sys

REQUIRED_FILES = ("functional.md", "technical.md", "architecture.md", "tasks.json")
VALID_STATUSES = {"pending", "in_progress", "completed"}
TASK_ID_PATTERN = re.compile(r"^task-\d{3,}$")


def main() -> int:
    parser = argparse.ArgumentParser(description="Valida el estado de cierre de una feature WIP.")
    parser.add_argument("feature_slug", help="Slug de la feature en docs/specs/wip/<slug>")
    parser.add_argument(
        "--move",
        action="store_true",
        help="Si pasa todas las validaciones, mueve la carpeta de wip/ a features/",
    )
    args = parser.parse_args()

    slug = args.feature_slug.strip()
    script_dir = Path(__file__).resolve().parent
    repo_root = script_dir.parent.parent.parent.parent

    wip_dir = repo_root / "docs" / "specs" / "wip" / slug
    features_root = repo_root / "docs" / "specs" / "features"
    dest_dir = features_root / slug

    errors: list[str] = []

    if not wip_dir.is_dir():
        print(f"ERROR: No existe la carpeta WIP: {wip_dir}", file=sys.stderr)
        return 1

    if dest_dir.exists():
        errors.append(f"Ya existe una feature finalizada con el mismo slug en {dest_dir}")

    for filename in REQUIRED_FILES:
        file_path = wip_dir / filename
        if not file_path.is_file():
            errors.append(f"Falta archivo obligatorio: {filename}")
        elif file_path.stat().st_size == 0:
            errors.append(f"Archivo obligatorio vacío: {filename}")

    arch_path = wip_dir / "architecture.md"
    if arch_path.is_file():
        arch_text = arch_path.read_text(encoding="utf-8")
        if "```mermaid" not in arch_text:
            errors.append("architecture.md debe incluir al menos un diagrama Mermaid (```mermaid)")

    tasks_path = wip_dir / "tasks.json"
    tasks_data = None
    if tasks_path.is_file():
        try:
            tasks_data = json.loads(tasks_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"tasks.json no es JSON válido: {exc}")

    if isinstance(tasks_data, dict):
        tasks = tasks_data.get("tasks")
        if not isinstance(tasks, list) or len(tasks) == 0:
            errors.append("tasks.json debe contener una lista no vacía en 'tasks'")
        else:
            seen_ids: set[str] = set()
            incomplete: list[str] = []
            for idx, task in enumerate(tasks, start=1):
                if not isinstance(task, dict):
                    errors.append(f"La tarea #{idx} no es un objeto JSON")
                    continue
                task_id = str(task.get("id", "")).strip()
                status = str(task.get("status", "")).strip()
                if not TASK_ID_PATTERN.match(task_id):
                    errors.append(f"ID de tarea inválido en posición #{idx}: {task_id!r} (esperado task-###)")
                elif task_id in seen_ids:
                    errors.append(f"ID de tarea duplicado: {task_id}")
                seen_ids.add(task_id)

                if status not in VALID_STATUSES:
                    errors.append(f"Estado inválido en {task_id}: {status!r}")
                elif status != "completed":
                    incomplete.append(f"{task_id} ({status})")

                evidence = task.get("evidence")
                if status == "completed" and (not isinstance(evidence, list) or len(evidence) == 0):
                    errors.append(f"La tarea {task_id} está 'completed' pero no registra 'evidence'")

            if incomplete:
                errors.append(
                    "Hay tareas sin completar (la feature NO está finalizada): " + ", ".join(incomplete)
                )
    elif tasks_data is not None:
        errors.append("La raíz de tasks.json debe ser un objeto JSON")

    if errors:
        print(f"NO LISTA: La feature '{slug}' no cumple criterios de cierre:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 2

    total_tasks = len(tasks_data["tasks"])
    print(f"OK: Feature '{slug}' validada ({total_tasks}/{total_tasks} tareas en estado completed).")

    if args.move:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        tasks_data["status"] = "completed"
        tasks_data["updated_at"] = now_iso
        tasks_data["completed_at"] = now_iso
        tasks_path.write_text(json.dumps(tasks_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        features_root.mkdir(parents=True, exist_ok=True)
        shutil.move(str(wip_dir), str(dest_dir))
        print(f"MOVIDA: {wip_dir.relative_to(repo_root)} -> {dest_dir.relative_to(repo_root)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
