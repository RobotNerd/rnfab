"""`rnfab doctor`: the Kaneo project and the Outline collection compared with the config."""

import json
import os
import shutil
import subprocess
import sys

import pytest
from doctor_fakes import (
    COLLECTION_ID,
    KANEO_KEY,
    OUTLINE_KEY,
    UNKNOWN_COLLECTION_ID,
    FakeKaneoProject,
    FakeOutline,
    Raw,
    closed_port_url,
)

from rnfab import expected

CONFIG = """\
config_version = 1
branch_prefix = "ex-"
format_command = ""
lint_command = ""
remote = "origin"
test_command = "pytest"
throwaway_test_dir = ".rnfab/local/throwaway-tests"

[kaneo]
project_id = "project-1"
project_slug = "EX"
url = "{kaneo_url}"
workspace_id = "workspace-1"

[outline]
collection_id = "6f1c9d52-3b7e-4c1a-9a53-0d2e8f4b7a10"
url = "{outline_url}"
"""


@pytest.fixture
def kaneo():
    fake = FakeKaneoProject()
    yield fake
    fake.close()


@pytest.fixture
def outline():
    fake = FakeOutline()
    yield fake
    fake.close()


@pytest.fixture
def repo(tmp_path, kaneo, outline):
    path = tmp_path / "repo"
    (path / ".rnfab").mkdir(parents=True)
    (path / ".rnfab/config.toml").write_text(CONFIG.format(kaneo_url=kaneo.url, outline_url=outline.url))
    (path / ".gitignore").write_text(".env\n.rnfab/local/\n")
    (path / ".env").write_text(f"KANEO_API_KEY={KANEO_KEY}\nOUTLINE_API_KEY={OUTLINE_KEY}\n")
    (path / "AGENTS.md").write_text("# Rules\n")
    (path / "CLAUDE.md").write_text("@AGENTS.md\n")
    shutil.copytree(expected.DEFAULT_GUIDELINES_FOLDER, path / expected.GUIDELINES_FOLDER)
    subprocess.run(["git", "init", "--quiet"], check=True, cwd=path)
    subprocess.run(["git", "add", "."], check=True, cwd=path)
    return path


def doctor(repo, *arguments, without=(), env=None):
    """Run `rnfab doctor`, with every group but the machine's unless flags are given.

    The machine group reads what this machine has installed, so a test can't fix its result. Keys
    named in `without` are in neither the environment nor .env.
    """
    arguments = arguments or ("--files", "--kaneo", "--outline")
    environment = {**os.environ, "KANEO_API_KEY": KANEO_KEY, "OUTLINE_API_KEY": OUTLINE_KEY}
    environment.update(env or {})
    for name in without:
        del environment[name]
        env_file = repo / ".env"
        env_file.write_text("".join(line for line in env_file.read_text().splitlines(True) if name not in line))
    return subprocess.run(
        [sys.executable, "-m", "rnfab", "doctor", *arguments],
        capture_output=True,
        check=False,
        cwd=repo,
        env=environment,
        text=True,
    )


def edit_config(repo, old, new):
    path = repo / ".rnfab/config.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def findings(result, group, kind):
    report = json.loads(result.stdout)
    return [item for item in report[kind] if item["check"].startswith(group)]


def only_problem(result, group):
    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert not findings(result, group, "warnings")
    problems = findings(result, group, "problems")
    assert len(problems) == 1, problems
    assert all(problems[0][field] for field in ("check", "detail", "fix"))
    for secret in (KANEO_KEY, OUTLINE_KEY):
        assert secret not in result.stdout + result.stderr
    return problems[0]


def test_no_problem_when_the_services_match_the_config(repo):
    result = doctor(repo)

    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report == {"ok": True, "problems": [], "warnings": []}


def test_no_request_is_made_when_only_the_files_are_checked(repo, kaneo, outline):
    result = doctor(repo, "--files")

    assert result.returncode == 0, result.stdout + result.stderr
    assert kaneo.requests == []
    assert outline.requests == []


def test_only_kaneo_is_asked_when_only_kaneo_is_checked(repo, kaneo, outline):
    result = doctor(repo, "--kaneo")

    assert result.returncode == 0, result.stdout + result.stderr
    assert kaneo.requests != []
    assert outline.requests == []


def break_refused(fake):
    fake.refuse = True


def break_project_slug(fake):
    fake.project["slug"] = "OTHER"


def break_project_workspace(fake):
    fake.project["workspaceId"] = "workspace-2"


def break_missing_column(fake):
    fake.columns = [column for column in fake.columns if column["slug"] != "in-review"]


def break_column_order(fake):
    fake.columns[1]["position"], fake.columns[2]["position"] = 2, 1


def break_done_not_final(fake):
    fake.columns[-1]["isFinal"] = False


def break_missing_label(fake):
    fake.labels.remove("tier-m")


@pytest.mark.parametrize(
    ("break_it", "mentions"),
    [
        (break_refused, "KANEO_API_KEY"),
        (break_project_slug, "OTHER"),
        (break_project_workspace, "workspace-2"),
        (break_missing_column, "in-review"),
        (break_column_order, "order"),
        (break_done_not_final, "done"),
        (break_missing_label, "tier-m"),
    ],
)
def test_problem_names_the_item_when_the_kaneo_project_differs(repo, kaneo, break_it, mentions):
    break_it(kaneo)

    problem = only_problem(doctor(repo), "kaneo")

    assert mentions in problem["detail"] + problem["fix"]


def test_problem_when_the_kaneo_key_is_missing(repo):
    problem = only_problem(doctor(repo, without=["KANEO_API_KEY"]), "kaneo")

    assert "KANEO_API_KEY" in problem["detail"]


def test_problem_when_the_kaneo_project_id_is_not_found(repo):
    edit_config(repo, 'project_id = "project-1"', 'project_id = "project-9"')

    problem = only_problem(doctor(repo), "kaneo")

    assert "project-9" in problem["detail"]


def test_problem_when_the_kaneo_workspace_in_the_config_differs(repo):
    edit_config(repo, 'workspace_id = "workspace-1"', 'workspace_id = "workspace-2"')

    problem = only_problem(doctor(repo), "kaneo")

    assert "workspace-2" in problem["detail"]


def test_warning_alone_when_the_kaneo_project_has_an_extra_column(repo, kaneo):
    kaneo.columns.insert(3, {"slug": "blocked", "position": 3, "isFinal": False})
    kaneo.columns[-1]["position"] = 4

    result = doctor(repo)

    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["problems"] == []
    assert len(report["warnings"]) == 1
    assert "blocked" in report["warnings"][0]["detail"]
    assert report["warnings"][0]["fix"]


def test_label_copies_on_tasks_do_not_count_as_workspace_labels(repo, kaneo):
    kaneo.labels.remove("bug")

    problem = only_problem(doctor(repo), "kaneo")

    assert "bug" in problem["detail"]


def break_collection_missing(fake):
    fake.collection_found = False


def break_no_spec_folder(fake):
    fake.tree = [{"id": "doc-1", "title": "A spec", "children": []}]


@pytest.mark.parametrize(
    ("break_it", "mentions"),
    [
        (break_refused, "OUTLINE_API_KEY"),
        (break_collection_missing, COLLECTION_ID),
        (break_no_spec_folder, "spec"),
    ],
)
def test_problem_names_the_item_when_the_outline_collection_differs(repo, outline, break_it, mentions):
    break_it(outline)

    problem = only_problem(doctor(repo), "outline")

    assert mentions in problem["detail"] + problem["fix"]


def test_problem_when_the_outline_key_is_missing(repo):
    problem = only_problem(doctor(repo, without=["OUTLINE_API_KEY"]), "outline")

    assert "OUTLINE_API_KEY" in problem["detail"]


def test_both_services_are_reported_and_the_files_still_checked_when_kaneo_is_down(repo, outline):
    (repo / ".rnfab/config.toml").write_text(CONFIG.format(kaneo_url=closed_port_url(), outline_url=outline.url))
    outline.tree = []
    (repo / "AGENTS.md").unlink()

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    report = json.loads(result.stdout)
    groups = sorted(problem["check"].split("-")[0] for problem in report["problems"])
    assert groups == ["agents", "kaneo", "outline"]


@pytest.mark.parametrize("collection_id", [UNKNOWN_COLLECTION_ID, "not an id!"], ids=["unknown-uuid", "not-an-id"])
def test_problem_when_the_outline_collection_id_is_unknown_or_invalid(repo, collection_id):
    edit_config(repo, COLLECTION_ID, collection_id)

    problem = only_problem(doctor(repo), "outline")

    assert collection_id in problem["detail"]


@pytest.mark.parametrize("body", [{}, [], None, {"data": None}], ids=["empty-object", "list", "null", "null-data"])
def test_kaneo_problem_and_outline_still_checked_when_kaneo_answers_in_an_unknown_shape(repo, kaneo, outline, body):
    kaneo.fail_with = (200, body)
    outline.tree = []

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    problems = json.loads(result.stdout)["problems"]
    assert [problem["check"] for problem in problems] == ["kaneo-response", "outline-spec"]
    assert all(problem[field] for problem in problems for field in ("check", "detail", "fix"))


def test_outline_problem_and_kaneo_still_checked_when_outline_answers_in_an_unknown_shape(repo, kaneo, outline):
    outline.collection_answer = {}
    kaneo.project["slug"] = "OTHER"

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    problems = json.loads(result.stdout)["problems"]
    assert [problem["check"] for problem in problems] == ["kaneo-project", "outline-response"]


@pytest.mark.parametrize("column_answer", [{}, "none"], ids=["object", "text"])
def test_kaneo_problem_when_the_columns_answer_is_not_a_list(repo, kaneo, column_answer):
    kaneo.columns = column_answer

    problem = only_problem(doctor(repo), "kaneo")

    assert problem["check"] == "kaneo-response"


@pytest.mark.parametrize("config", [b"config_version = 1\n\xff\xfe", b"config_version = [\n"], ids=["not-utf8", "toml"])
def test_both_services_report_a_problem_when_the_config_cannot_be_read(repo, config):
    (repo / ".rnfab/config.toml").write_bytes(config)

    result = doctor(repo, "--kaneo", "--outline")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert [problem["check"] for problem in json.loads(result.stdout)["problems"]] == ["kaneo-config", "outline-config"]


@pytest.mark.parametrize("service", ["kaneo", "outline"])
@pytest.mark.parametrize("padding", [0, 255], ids=["echoed", "cut-where-the-text-is-shortened"])
def test_the_key_never_reaches_the_output_when_the_service_echoes_it_in_an_error(
    repo, kaneo, outline, service, padding
):
    fake, key = (kaneo, KANEO_KEY) if service == "kaneo" else (outline, OUTLINE_KEY)
    fake.fail_with = (500, {"message": "x" * padding + f" upstream rejected {key}"})

    result = doctor(repo, f"--{service}")

    assert result.returncode == 1
    assert [problem["check"] for problem in json.loads(result.stdout)["problems"]] == [f"{service}-unreachable"]
    assert key not in result.stdout + result.stderr
    # A cut-off key would still be most of the key.
    assert key[:8] not in result.stdout + result.stderr


@pytest.mark.parametrize("items", [[None], [{}], ["text"], [[]]], ids=["null", "empty-object", "text", "list"])
@pytest.mark.parametrize("what", ["labels", "columns"])
def test_kaneo_problem_and_outline_still_checked_when_a_list_holds_the_wrong_items(repo, kaneo, outline, what, items):
    if what == "labels":
        kaneo.labels_answer = items
    else:
        kaneo.columns = items
    outline.tree = []

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert [problem["check"] for problem in json.loads(result.stdout)["problems"]] == ["kaneo-response", "outline-spec"]


@pytest.mark.parametrize("items", [[None], [{}]], ids=["null", "empty-object"])
def test_outline_problem_and_kaneo_still_checked_when_the_documents_are_the_wrong_items(repo, kaneo, outline, items):
    outline.tree = items
    kaneo.project["slug"] = "OTHER"

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert [problem["check"] for problem in json.loads(result.stdout)["problems"]] == [
        "kaneo-project",
        "outline-response",
    ]


@pytest.mark.parametrize("service", ["kaneo", "outline"])
def test_one_problem_and_the_other_service_checked_when_the_service_url_is_not_a_url(repo, kaneo, outline, service):
    edit_config(repo, f'url = "{(kaneo if service == "kaneo" else outline).url}"', 'url = "bad"')
    other = outline if service == "kaneo" else kaneo
    other.tree = []
    kaneo.project["slug"] = "OTHER"

    result = doctor(repo)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    checks = [problem["check"] for problem in json.loads(result.stdout)["problems"]]
    assert f"{service}-unreachable" in checks
    assert len(checks) == 2


@pytest.mark.parametrize("service", ["kaneo", "outline"])
def test_one_problem_and_the_other_service_checked_when_an_answer_is_cut_off(repo, kaneo, outline, service):
    (kaneo if service == "kaneo" else outline).cut_off = True

    result = doctor(repo, f"--{service}")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert [problem["check"] for problem in json.loads(result.stdout)["problems"]] == [f"{service}-unreachable"]


def echo_in_slug(fake):
    fake.project["slug"] = KANEO_KEY


def echo_in_workspace(fake):
    fake.project["workspaceId"] = KANEO_KEY


def echo_in_column(fake):
    fake.columns.append({"slug": KANEO_KEY, "position": 9, "isFinal": False})


@pytest.mark.parametrize("echo", [echo_in_slug, echo_in_workspace, echo_in_column])
def test_the_key_never_reaches_either_stream_when_a_successful_answer_echoes_it(repo, kaneo, echo):
    echo(kaneo)

    result = doctor(repo, "--kaneo")

    assert result.stdout.strip()
    assert KANEO_KEY not in result.stdout
    assert KANEO_KEY not in result.stderr
    assert "***" in result.stdout + result.stderr


def test_a_short_key_never_reaches_either_stream_when_a_successful_answer_echoes_it(repo, kaneo):
    kaneo.key = "fakekey"
    kaneo.project["slug"] = "fakekey"

    result = doctor(repo, "--kaneo", env={"KANEO_API_KEY": "fakekey"})

    assert "fakekey" not in result.stdout
    assert "fakekey" not in result.stderr
    assert "***" in result.stdout


def shown_text(result):
    """Everything doctor shows, with the report read as text, so JSON escapes can't hide what is in it."""
    report = json.loads(result.stdout)
    findings = report["problems"] + report["warnings"]
    return "".join(item["detail"] + item["fix"] for item in findings) + result.stderr


URL_KEY = "ab/cd efgh&ij"
JSON_KEY = 'k"ab\\cd-\u00e9 12'


@pytest.mark.parametrize(
    "form",
    ["ab%2Fcd%20efgh%26ij", "ab%2fcd%20efgh%26ij", "ab/cd%20efgh%26ij", "ab%2Fcd+efgh%26ij", "ab%2fcd+efgh%26ij"],
)
def test_the_key_is_hidden_in_each_url_encoded_form_when_a_successful_answer_echoes_it(repo, kaneo, form):
    kaneo.key = URL_KEY
    kaneo.project["slug"] = form

    result = doctor(repo, "--kaneo", env={"KANEO_API_KEY": URL_KEY})

    assert form not in shown_text(result)
    assert "***" in result.stdout


@pytest.mark.parametrize(
    ("key", "form"),
    [
        (JSON_KEY, json.dumps(JSON_KEY)[1:-1]),
        (JSON_KEY, json.dumps(JSON_KEY)[1:-1].replace("\\u00e9", "\\u00E9")),
        (JSON_KEY, json.dumps(JSON_KEY, ensure_ascii=False)[1:-1]),
        (URL_KEY, json.dumps(URL_KEY)[1:-1].replace("/", "\\/")),
    ],
    ids=["escaped", "escaped-upper-case", "not-ascii-escaped", "slash-escaped"],
)
def test_the_key_is_hidden_in_each_json_form_when_an_error_body_echoes_it(repo, kaneo, key, form):
    kaneo.key = key
    kaneo.fail_with = (500, Raw('{"message": "rejected ' + form + '"}'))

    result = doctor(repo, "--kaneo", env={"KANEO_API_KEY": key})

    shown = shown_text(result)
    assert form not in shown
    assert key not in shown
    assert "rejected" in shown


@pytest.mark.parametrize(
    "content", [b"\xff\xfe", b"not a pair\n", b'KANEO_API_KEY="open\n'], ids=["not-utf8", "bad-line", "open-quote"]
)
def test_one_key_problem_for_each_service_when_the_env_file_cannot_be_read(repo, content):
    (repo / ".env").write_bytes(content)
    environment_without_keys = {"KANEO_API_KEY": "", "OUTLINE_API_KEY": ""}

    result = doctor(repo, "--kaneo", "--outline", env=environment_without_keys)

    assert "Traceback" not in result.stderr
    assert sorted(problem["check"] for problem in json.loads(result.stdout)["problems"]) == ["kaneo-key", "outline-key"]


@pytest.mark.parametrize("service", ["kaneo", "outline"])
@pytest.mark.parametrize("section", ['{name} = "oops"\n', "{name} = 5\n"], ids=["text", "number"])
def test_one_problem_and_the_other_service_checked_when_a_section_is_not_a_table(
    repo, kaneo, outline, service, section
):
    path = repo / ".rnfab/config.toml"
    config = path.read_text()
    start = config.index(f"[{service}]")
    next_table = config.find("\n[", start + 1)
    config = config[:start] + (config[next_table + 1 :] if next_table != -1 else "")
    path.write_text(config.replace("config_version = 1\n", "config_version = 1\n" + section.format(name=service), 1))
    kaneo.project["slug"] = "OTHER"
    outline.tree = []

    result = doctor(repo, "--kaneo", "--outline")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    checks = [problem["check"] for problem in json.loads(result.stdout)["problems"]]
    assert f"{service}-config" in checks
    assert len(checks) == 2


@pytest.mark.parametrize("value", ["5", "[1]", "true"])
def test_problem_when_a_required_setting_is_not_text(repo, kaneo, value):
    edit_config(repo, 'project_slug = "EX"', f"project_slug = {value}")

    problem = only_problem(doctor(repo, "--kaneo"), "kaneo")

    assert problem["check"] == "kaneo-config"
    assert "project_slug" in problem["detail"]


def test_one_key_problem_for_each_service_when_the_env_file_is_not_readable(repo):
    if os.geteuid() == 0:
        pytest.skip("root reads every file")
    (repo / ".env").chmod(0)

    result = doctor(repo, "--kaneo", "--outline", env={"KANEO_API_KEY": "", "OUTLINE_API_KEY": ""})

    assert "Traceback" not in result.stderr
    assert sorted(problem["check"] for problem in json.loads(result.stdout)["problems"]) == ["kaneo-key", "outline-key"]
