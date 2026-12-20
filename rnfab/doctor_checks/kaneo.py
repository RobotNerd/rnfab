"""The kaneo group: compare the Kaneo project and workspace with the config and the expected columns and labels.

Only reads. It asks Kaneo with the .env API key, so it needs the network, and it creates nothing.
"""

from rnfab import expected
from rnfab.backends.kaneo import KaneoApi
from rnfab.backends.rest import RestError
from rnfab.doctor_checks import Findings
from rnfab.doctor_services import (
    MalformedResponse,
    read_key,
    read_settings,
    report_failure,
    report_malformed,
    require_list,
)

NAME = "kaneo"
SUMMARY = "check the Kaneo project's id, slug, workspace, columns, and labels (needs the network)"
KEY_NAME = "KANEO_API_KEY"
# Kaneo answers 400 for a project id it doesn't know.
NOT_FOUND_STATUSES = (400, 404)
SETUP_HINT = "See Setup in the README."


def check(repo_root):
    findings = Findings()
    settings = read_settings(repo_root, "kaneo", ("project_id", "project_slug", "url", "workspace_id"), NAME, findings)
    key = read_key(repo_root, KEY_NAME, NAME, findings) if settings else None
    if key:
        try:
            check_project(KaneoApi(settings["url"], key), settings, findings)
        except RestError as error:
            report_failure(error, "Kaneo", KEY_NAME, key, NAME, findings)
        except (KeyError, TypeError, MalformedResponse) as error:
            report_malformed(error, "Kaneo", NAME, findings)
    return findings


def check_project(api, settings, findings):
    try:
        project = api.get_project(settings["project_id"])
    except RestError as error:
        if error.status not in NOT_FOUND_STATUSES:
            raise
        findings.problem(
            "kaneo-project",
            f"no Kaneo project has the id {settings['project_id']}",
            "Set kaneo.project_id to the id in the project's URL.",
        )
        return
    if project["slug"] != settings["project_slug"]:
        findings.problem(
            "kaneo-project",
            f"the project's slug is {project['slug']}, and the config has {settings['project_slug']}",
            f"Set kaneo.project_slug to {project['slug']}, or fix kaneo.project_id.",
        )
    workspace_matches = project["workspaceId"] == settings["workspace_id"]
    if not workspace_matches:
        findings.problem(
            "kaneo-project",
            f"the project is in workspace {project['workspaceId']}, and the config has {settings['workspace_id']}",
            f"Set kaneo.workspace_id to {project['workspaceId']}, or fix kaneo.project_id.",
        )
    check_columns(require_list(api.list_columns(settings["project_id"]), "columns"), findings)
    # Labels belong to the workspace, so the wrong one has none worth checking.
    if workspace_matches:
        check_labels(require_list(api.list_workspace_labels(settings["workspace_id"]), "labels"), findings)


def check_columns(columns, findings):
    columns = sorted(columns, key=lambda column: column["position"])
    slugs = [column["slug"] for column in columns]
    missing = [slug for slug in expected.KANEO_COLUMNS if slug not in slugs]
    if missing:
        findings.problem(
            "kaneo-columns",
            f"the project has no column named {', '.join(missing)}",
            f"Add the column. {SETUP_HINT}",
        )
    present = [slug for slug in slugs if slug in expected.KANEO_COLUMNS]
    if present != [slug for slug in expected.KANEO_COLUMNS if slug in present]:
        findings.problem(
            "kaneo-columns",
            f"the columns are in the order {', '.join(present)}",
            f"Reorder them as {', '.join(expected.KANEO_COLUMNS)}.",
        )
    final = [column for column in columns if column["slug"] == expected.KANEO_FINAL_COLUMN]
    if final and not final[0]["isFinal"]:
        findings.problem(
            "kaneo-columns",
            f"the {expected.KANEO_FINAL_COLUMN} column isn't marked final",
            f"Mark {expected.KANEO_FINAL_COLUMN} as the final column.",
        )
    extra = [slug for slug in slugs if slug not in expected.KANEO_COLUMNS]
    if extra:
        findings.warning(
            "kaneo-columns",
            f"the project has a column that nothing reads: {', '.join(extra)}",
            "Delete it, unless you use it by hand.",
        )


def check_labels(labels, findings):
    # The list also holds each task's own copy of a label, and only the ones with no task are the workspace's.
    names = {label["name"] for label in labels if not label.get("taskId")}
    missing = [name for name in expected.KANEO_LABELS if name not in names]
    if missing:
        findings.problem(
            "kaneo-labels",
            f"the workspace has no label named {', '.join(missing)}",
            f"Create the label in the workspace. {SETUP_HINT}",
        )
