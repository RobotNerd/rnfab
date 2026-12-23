"""`rnfab setup services`: create what the repo is missing in Kaneo and Outline, and write the ids to the config.

It reads both services first, and stops before any change when a configured id isn't there. Each id is saved as
soon as it is known, so a rerun after a failure finds what the first run made. It deletes only the default columns
of a project it creates in the run. Prints {"changes", "dry_run", "message"} as JSON on stdout. Exits 1 on an error,
with the reason on stderr.
"""

import argparse
import copy
import json
import sys

from rnfab import expected
from rnfab.backends.kaneo import KaneoApi
from rnfab.backends.outline import OutlineApi
from rnfab.backends.rest import RestError
from rnfab.config import CONFIG_PATH, ConfigError, find_repo_root, lookup
from rnfab.config_edit import ConfigEditError, join_lines, parse, set_string_values, split_lines, verify
from rnfab.env import EnvError, find_env_path, load_env, require_secret
from rnfab.setup_files import SetupError, read_text, write_text

# Kaneo answers 400 for a project id it doesn't know.
KANEO_NOT_FOUND_STATUSES = (400, 404)
# Outline answers 400 for an id that isn't a UUID, 404 for one it doesn't know, and 403 for one the key can't see.
OUTLINE_NOT_FOUND_STATUSES = (400, 403, 404)
PROJECT_ICON = "Layout"
SPEC_FOLDER_TEXT = "Specs and questions docs, one per feature."
LABEL_COLORS = {
    "bug": "#DC2626",
    "chore": "#6B7280",
    "deferred": "#9CA3AF",
    "docs": "#0891B2",
    "epic": "#7C3AED",
    "feature": "#2563EB",
    "follow-up": "#D97706",
    "manual": "#CA8A04",
    "needs-refinement": "#EA580C",
    "refactor": "#059669",
    "tier-l": "#B91C1C",
    "tier-m": "#F59E0B",
    "tier-s": "#16A34A",
    "validation": "#DB2777",
    "wont-do": "#4B5563",
}


class Run:
    """The changes a run makes. In a dry run each one is listed and not made."""

    def __init__(self, dry_run):
        self.dry_run = dry_run
        self.changes = []

    def make(self, description, action, planned_result=None):
        """Make a change and list it once it is made. A failed change isn't listed."""
        result = planned_result if self.dry_run else action()
        self.changes.append(description)
        return result


class ConfigFile:
    def __init__(self, path, dry_run):
        self.path = path
        self.dry_run = dry_run

    def save(self, table, key, value):
        """Set a key's text value. Does nothing when it already has it."""
        text = read_text(self.path)
        if text is None:
            raise SetupError(f"{CONFIG_PATH} doesn't exist; run `rnfab setup files` first")
        new_text = edited_text(text, table, key, value)
        if new_text is not None and not self.dry_run:
            write_text(self.path, new_text)


def edited_text(text, table, key, value):
    """Return the config text with a key set to the value, or None when it already has it."""
    config = parse(text, CONFIG_PATH)
    if lookup(config, f"{table}.{key}" if table else key) == value:
        return None
    lines, ending = split_lines(text)
    expected_config = copy.deepcopy(config)
    (expected_config.setdefault(table, {}) if table else expected_config)[key] = value
    new_text = join_lines(set_string_values(lines, config, [(table, key, value)]), ending)
    verify(new_text, expected_config, CONFIG_PATH)
    return new_text


def check_ids_can_be_saved(text, settings):
    """Raise, before any change, if an id the run may write can't be written to the config."""
    for table, key in (("kaneo", "project_id"), ("kaneo", "workspace_id"), ("outline", "collection_id")):
        if settings[f"{table}.{key}"]:
            continue
        try:
            text = edited_text(text, table, key, "rnfab-preflight-id") or text
        except ConfigEditError as error:
            raise SetupError(
                f"{table}.{key} can't be saved in {CONFIG_PATH} ({error}), so nothing was created"
            ) from None


def main(argv=None, start=None):
    arguments = parse_arguments(argv)
    run = Run(arguments.dry_run)
    code = 0
    try:
        root = find_repo_root(start)
        execute(root, arguments, run)
    except (ConfigError, ConfigEditError, EnvError, RestError, SetupError) as error:
        print(f"error: {error}", file=sys.stderr)
        code = 1
    except OSError as error:
        print(f"error: {error.strerror or type(error).__name__}: {error.filename or ''}".rstrip(": "), file=sys.stderr)
        code = 1
    count = len(run.changes)
    plural = "change" if count == 1 else "changes"
    if not count:
        message = "nothing to create"
    elif arguments.dry_run:
        message = f"{count} {plural} would be made"
    else:
        message = f"{count} {plural} made"
    print(json.dumps({"changes": run.changes, "dry_run": arguments.dry_run, "message": message}, indent=2))
    print(f"rnfab setup services: {message}", file=sys.stderr)
    return code


def parse_arguments(argv):
    parser = argparse.ArgumentParser(prog="rnfab setup services", description=__doc__.splitlines()[0])
    parser.add_argument(
        "--collection-name", help="the Outline collection to find or create; default: the slug in lowercase"
    )
    parser.add_argument("--dry-run", action="store_true", help="list what would be created, and make no change")
    parser.add_argument("--project-name", help="the name of a Kaneo project to create; default: the slug")
    return parser.parse_args(argv)


def execute(root, arguments, run):
    config_path = root / CONFIG_PATH
    text = read_text(config_path)
    if text is None:
        raise SetupError(f"{CONFIG_PATH} doesn't exist; run `rnfab setup files` first")
    config = parse(text, CONFIG_PATH)
    settings = read_settings(config)
    check_ids_can_be_saved(text, settings)
    env_path = find_env_path(root)
    secrets = load_env(env_path)
    kaneo = KaneoApi(settings["kaneo.url"], require_secret(secrets, "KANEO_API_KEY", env_path))
    outline = OutlineApi(settings["outline.url"], require_secret(secrets, "OUTLINE_API_KEY", env_path))
    slug = settings["kaneo.project_slug"]

    # Read both services before changing either, so a wrong id stops everything.
    project = find_project(kaneo, settings)
    collection = find_collection(outline, settings, arguments.collection_name or slug.lower())

    saved = ConfigFile(config_path, run.dry_run)
    workspace_id = project["workspaceId"] if project else settings["kaneo.workspace_id"]
    is_new_project = project is None
    if is_new_project:
        project = run.make(
            f"create the Kaneo project {slug}",
            lambda: kaneo.create_project(workspace_id, arguments.project_name or slug, slug, PROJECT_ICON),
            {"id": "", "workspaceId": workspace_id},
        )
    saved.save("kaneo", "project_id", project["id"])
    saved.save("kaneo", "workspace_id", workspace_id)
    ensure_columns(kaneo, run, project["id"], is_new_project)
    ensure_labels(kaneo, run, workspace_id)

    is_new_collection = collection is None
    if is_new_collection:
        name = arguments.collection_name or slug.lower()
        collection = run.make(
            f"create the Outline collection {name}", lambda: outline.create_collection(name), {"id": ""}
        )
    saved.save("outline", "collection_id", collection["id"])
    ensure_spec_folder(outline, run, collection["id"], is_new_collection)


def read_settings(config):
    """Return the settings setup reads, each as a string, with "" for an id that isn't set yet."""
    settings = {}
    for key in ("kaneo.project_id", "kaneo.project_slug", "kaneo.url", "kaneo.workspace_id"):
        settings[key] = string_setting(config, key)
    for key in ("outline.collection_id", "outline.url"):
        settings[key] = string_setting(config, key)
    blank = [key for key, value in settings.items() if value and not value.strip()]
    if blank:
        raise SetupError(f"{', '.join(blank)} in {CONFIG_PATH} is blank, so nothing was created")
    missing = [key for key in ("kaneo.project_slug", "kaneo.url", "outline.url") if not settings[key]]
    if missing:
        raise SetupError(f"{', '.join(missing)} isn't set in {CONFIG_PATH}")
    return settings


def string_setting(config, key):
    value = lookup(config, key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise SetupError(f"{key} in {CONFIG_PATH} must be a string, not {type(value).__name__}, so nothing was created")
    return value


def find_project(kaneo, settings):
    """Return the project the config names, or None when it has none yet. Raises when its id isn't in Kaneo."""
    project_id, workspace_id = settings["kaneo.project_id"], settings["kaneo.workspace_id"]
    if project_id:
        try:
            project = kaneo.get_project(project_id)
        except RestError as error:
            if error.status not in KANEO_NOT_FOUND_STATUSES:
                raise
            raise SetupError(
                f"Kaneo has no project with the id {project_id} (kaneo.project_id), so nothing was created"
            ) from None
        if project["slug"] != settings["kaneo.project_slug"]:
            raise SetupError(
                f"the Kaneo project {project_id} (kaneo.project_id) has the slug {project['slug']}, "
                f"not {settings['kaneo.project_slug']} (kaneo.project_slug), so nothing was created"
            )
        if workspace_id and project["workspaceId"] != workspace_id:
            raise SetupError(
                f"the Kaneo project {project_id} is in the workspace {project['workspaceId']}, not {workspace_id} "
                "(kaneo.workspace_id), so nothing was created"
            )
        return project
    if not workspace_id:
        raise SetupError(
            "kaneo.workspace_id isn't set, so setup can't find or create the project. Set it in the config."
        )
    try:
        projects = kaneo.list_projects(workspace_id)
    except RestError as error:
        if error.status not in KANEO_NOT_FOUND_STATUSES:
            raise
        raise SetupError(
            f"Kaneo has no workspace with the id {workspace_id} (kaneo.workspace_id), so nothing was created"
        ) from None
    return next((project for project in projects if project["slug"] == settings["kaneo.project_slug"]), None)


def find_collection(outline, settings, name):
    collection_id = settings["outline.collection_id"]
    if collection_id:
        try:
            return outline.get_collection(collection_id)
        except RestError as error:
            if error.status not in OUTLINE_NOT_FOUND_STATUSES:
                raise
            raise SetupError(
                f"Outline has no collection with the id {collection_id} (outline.collection_id), "
                "or the key can't read it, so nothing was created"
            ) from None
    return next((collection for collection in outline.list_collections() if collection["name"] == name), None)


def column_name(slug):
    return slug.replace("-", " ").title()


def ensure_columns(kaneo, run, project_id, is_new_project):
    required = expected.KANEO_COLUMNS
    if run.dry_run and is_new_project:
        # The project's default columns can't be read before it exists, so the plan names the end state: Kaneo's
        # defaults that setup needs are kept, the missing ones are created, and the unused ones are deleted.
        run.make(
            f"give the new Kaneo project the columns {', '.join(required)}, and delete its other default columns",
            lambda: None,
        )
        return
    columns = sorted(kaneo.list_columns(project_id), key=lambda column: column["position"])
    if is_new_project and columns:
        # Kaneo gives a new project default columns. It has no tasks yet, so the unused ones are safe to delete.
        for column in [column for column in columns if column["slug"] not in required]:
            run.make(
                f"delete the default Kaneo column {column['slug']}",
                lambda column=column: kaneo.delete_column(column["id"], column["slug"]),
            )
            columns.remove(column)
    by_slug = {column["slug"]: column for column in columns}
    for slug in required:
        is_final = slug == expected.KANEO_FINAL_COLUMN
        if slug not in by_slug:
            column = run.make(
                f"create the Kaneo column {slug}",
                lambda slug=slug, is_final=is_final: create_column(kaneo, project_id, slug, is_final),
                {"id": f"new:{slug}", "isFinal": is_final, "slug": slug},
            )
            columns.append(column)
            by_slug[slug] = column
        elif is_final and not by_slug[slug]["isFinal"]:
            run.make(
                f"mark the Kaneo column {slug} final",
                lambda slug=slug: kaneo.mark_column_final(by_slug[slug]["id"], slug),
            )
    required_ids = [by_slug[slug]["id"] for slug in required]
    extra_ids = [column["id"] for column in columns if column["id"] not in required_ids]
    if [column["id"] for column in columns] != required_ids + extra_ids:
        run.make("put the Kaneo columns in order", lambda: kaneo.reorder_columns(project_id, required_ids + extra_ids))


def create_column(kaneo, project_id, slug, is_final):
    column = kaneo.create_column(project_id, column_name(slug), is_final)
    if column["slug"] != slug:
        raise SetupError(f"Kaneo named the new column {column['slug']!r}, not {slug!r}")
    return column


def ensure_labels(kaneo, run, workspace_id):
    # A label with a task id is that task's copy, not the workspace's label.
    existing = {label["name"] for label in kaneo.list_workspace_labels(workspace_id) if not label.get("taskId")}
    for name in expected.KANEO_LABELS:
        if name not in existing:
            run.make(
                f"create the Kaneo label {name}",
                lambda name=name: kaneo.create_label(workspace_id, name, LABEL_COLORS[name]),
            )


def ensure_spec_folder(outline, run, collection_id, is_new_collection):
    # A collection that a dry run didn't create has no id to read.
    titles = (
        [] if run.dry_run and is_new_collection else [node["title"] for node in outline.document_tree(collection_id)]
    )
    if expected.OUTLINE_SPEC_FOLDER not in titles:
        run.make(
            f"create the Outline {expected.OUTLINE_SPEC_FOLDER} folder",
            lambda: outline.create_document(expected.OUTLINE_SPEC_FOLDER, SPEC_FOLDER_TEXT, collection_id),
        )
