"""The outline group: compare the Outline collection with the config and the folder the skills write to.

Only reads. It asks Outline with the .env API key, so it needs the network, and it creates nothing.
"""

from rnfab import expected
from rnfab.backends.outline import OutlineApi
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

NAME = "outline"
SUMMARY = "check the Outline collection and its spec folder (needs the network)"
KEY_NAME = "OUTLINE_API_KEY"
# Outline answers 400 for an id that isn't a UUID, 404 for one it doesn't know, and 403 for one the key can't see.
NOT_FOUND_STATUSES = (400, 403, 404)


def check(repo_root):
    findings = Findings()
    settings = read_settings(repo_root, "outline", ("collection_id", "url"), NAME, findings)
    key = read_key(repo_root, KEY_NAME, NAME, findings) if settings else None
    if key:
        try:
            check_collection(OutlineApi(settings["url"], key), settings["collection_id"], findings)
        except RestError as error:
            report_failure(error, "Outline", KEY_NAME, key, NAME, findings)
        except (KeyError, TypeError, MalformedResponse) as error:
            report_malformed(error, "Outline", NAME, findings)
    return findings


def check_collection(api, collection_id, findings):
    # A refused key is its own problem, which the collection's own 403 would otherwise hide.
    api.auth_info()
    try:
        api.get_collection(collection_id)
    except RestError as error:
        if error.status not in NOT_FOUND_STATUSES:
            raise
        findings.problem(
            "outline-collection",
            f"no Outline collection has the id {collection_id}, or the key can't read it",
            "Set outline.collection_id to the collection's id.",
        )
        return
    titles = [node["title"] for node in require_list(api.document_tree(collection_id), "documents")]
    if expected.OUTLINE_SPEC_FOLDER not in titles:
        findings.problem(
            "outline-spec",
            f"the collection has no {expected.OUTLINE_SPEC_FOLDER} folder",
            f"Create a doc titled {expected.OUTLINE_SPEC_FOLDER} at the top of the collection.",
        )
