from __future__ import annotations

from typing import Any


GITHUB_HOTFIX_TASKS_METADATA_KEY = "_engos_github_hotfix_deployment_tasks"
MAX_GITHUB_HOTFIX_TASKS = 50


def clean_github_hotfix_task_names(value: Any) -> list[str]:
    """Validate exact provider task names used to classify production hotfix deployments."""
    if not isinstance(value, list):
        raise ValueError("GitHub hotfix task mappings must be a list of exact task names.")
    if len(value) > MAX_GITHUB_HOTFIX_TASKS:
        raise ValueError(f"Map no more than {MAX_GITHUB_HOTFIX_TASKS} GitHub hotfix task names per repository.")

    cleaned: list[str] = []
    seen: set[str] = set()
    for raw_name in value:
        if not isinstance(raw_name, str):
            raise ValueError("GitHub hotfix task names must be text.")
        name = raw_name.strip()
        if not name or len(name) > 255 or any(ord(character) < 32 for character in name):
            raise ValueError("Each GitHub hotfix task name must contain 1–255 printable characters.")
        normalized = name.casefold()
        if normalized in seen:
            raise ValueError("GitHub hotfix task names cannot contain duplicates.")
        seen.add(normalized)
        cleaned.append(name)
    return cleaned
