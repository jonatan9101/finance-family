#!/usr/bin/env python3
"""Crea la estructura inicial de una nueva feature en docs/specs/wip/<feature-slug>/.

Uso:
    python .agents/skills/feature-specs/scripts/scaffold_feature.py <feature-slug> [--title "Titulo legible"]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import unicodedata


def slugify(raw: str) -> str:
    normalized = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.strip().lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug


def title_from_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("-") if part)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inicializa la estructura de specs de una nueva feature.")
    parser.add_argument("feature_name", help="Nombre o slug de la feature (ej. authenticate-users)")
    parser.add_argument("--title", default=None, help="Título legible opcional para la feature")
    args = parser.parse_args()

    slug = slugify(args.feature_name)
    if not slug or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        print(f"ERROR: Nombre de feature inválido: {args.feature_name!r}", file=sys.stderr)
        return 1

    title = args.title.strip() if args.title else title_from_slug(slug)

    script_dir = Path(__file__).resolve().parent
    skill_dir = script_dir.parent
    resources_dir = skill_dir / "resources"
    repo_root = skill_dir.parent.parent.parent

    specs_dir = repo_root / "docs" / "specs"
    wip_dir = specs_dir / "wip"
    features_dir = specs_dir / "features"
    wip_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    target_wip = wip_dir / slug
    target_done = features_dir / slug

    if target_wip.exists():
        print(f"ERROR: La feature '{slug}' ya existe en {target_wip}", file=sys.stderr)
        return 2
    if target_done.exists():
        print(f"ERROR: La feature '{slug}' ya fue finalizada en {target_done}", file=sys.stderr)
        return 2

    now = datetime.now(timezone.utc)
    replacements = {
        "{{FEATURE_SLUG}}": slug,
        "{{FEATURE_TITLE}}": title,
        "{{DATE}}": now.strftime("%Y-%m-%d"),
        "{{TIMESTAMP}}": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    template_map = {
        "functional.template.md": "functional.md",
        "technical.template.md": "technical.md",
        "architecture.template.md": "architecture.md",
        "tasks.template.json": "tasks.json",
    }

    target_wip.mkdir(parents=True, exist_ok=False)
    created_files: list[Path] = []
    for template_name, output_name in template_map.items():
        template_path = resources_dir / template_name
        if not template_path.exists():
            print(f"ERROR: Falta plantilla {template_path}", file=sys.stderr)
            return 3
        content = template_path.read_text(encoding="utf-8")
        for placeholder, value in replacements.items():
            content = content.replace(placeholder, value)
        output_path = target_wip / output_name
        output_path.write_text(content, encoding="utf-8")
        created_files.append(output_path)

    print(f"OK: Feature '{slug}' inicializada en {target_wip.relative_to(repo_root)}")
    for file_path in created_files:
        print(f"  - {file_path.relative_to(repo_root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
