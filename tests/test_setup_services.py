"""`rnfab setup services`: the Kaneo project, columns, and labels, and the Outline collection, created when missing."""

import json
import os
import subprocess
import sys
import tomllib

import pytest
from setup_fakes import KANEO_KEY, OUTLINE_KEY, WORKSPACE_ID, FakeKaneo, FakeOutline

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
# The project.
project_id = "{project_id}"
project_slug = "EX"
url = "{kaneo_url}"
workspace_id = "{workspace_id}"

[outline]
collection_id = "{collection_id}"
url = "{outline_url}"
"""


@pytest.fixture
def kaneo():
    fake = FakeKaneo()
    yield fake
    fake.close()


@pytest.fixture
def outline():
    fake = FakeOutline()
    yield fake
    fake.close()


def make_repo(tmp_path, kaneo, outline, project_id="", workspace_id=WORKSPACE_ID, collection_id=""):
    repo = tmp_path / "repo"
    (repo / ".rnfab").mkdir(parents=True)
    subprocess.run(["git", "init", "--quiet"], check=True, cwd=repo)
    config = CONFIG.format(
        collection_id=collection_id,
        kaneo_url=kaneo.url,
        outline_url=outline.url,
        project_id=project_id,
        workspace_id=workspace_id,
    )
    (repo / ".rnfab/config.toml").write_text(config)
    (repo / ".env").write_text(f"KANEO_API_KEY={KANEO_KEY}\nOUTLINE_API_KEY={OUTLINE_KEY}\n")
    (repo / ".gitignore").write_text(".env\n.rnfab/local/\n")
    return repo


CREDENTIAL_WORDS = ("KEY", "PASSWORD", "SECRET", "TOKEN", "WEBHOOK")


def fake_environment():
    """The environment with the fake keys, and none of the developer's credentials, which would override them."""
    environment = {
        name: value for name, value in os.environ.items() if not any(word in name.upper() for word in CREDENTIAL_WORDS)
    }
    return {**environment, "KANEO_API_KEY": KANEO_KEY, "OUTLINE_API_KEY": OUTLINE_KEY}


def rnfab(repo, *arguments):
    command = [sys.executable, "-m", "rnfab", *arguments]
    return subprocess.run(
        command,
        capture_output=True,
        check=False,
        cwd=repo,
        env=fake_environment(),
        stdin=subprocess.DEVNULL,
        text=True,
    )


def config_of(repo):
    return tomllib.loads((repo / ".rnfab/config.toml").read_text())


def test_everything_is_created_then_nothing_when_no_service_has_anything(tmp_path, kaneo, outline):
    repo = make_repo(tmp_path, kaneo, outline)

    first = rnfab(repo, "setup", "services")
    kaneo_requests, outline_requests = len(kaneo.changes()), len(outline.changes())
    doctor = rnfab(repo, "doctor", "--kaneo", "--outline")
    second = rnfab(repo, "setup", "services")

    assert first.returncode == 0, first.stderr
    project = next(iter(kaneo.projects.values()))
    assert len(kaneo.projects) == 1 and project["slug"] == "EX"
    assert kaneo.ordered(project["id"]) == list(expected.KANEO_COLUMNS)
    assert [column["isFinal"] for column in kaneo.columns[project["id"]]] == [False, False, False, True]
    assert sorted(label["name"] for label in kaneo.labels) == sorted(expected.KANEO_LABELS)
    assert [collection["name"] for collection in outline.collections.values()] == ["ex"]
    collection_id = next(iter(outline.collections))
    assert [document["title"] for document in outline.documents[collection_id]] == ["spec"]
    config = config_of(repo)
    assert config["kaneo"]["project_id"] == project["id"]
    assert config["kaneo"]["workspace_id"] == WORKSPACE_ID
    assert config["outline"]["collection_id"] == collection_id
    assert "# The project." in (repo / ".rnfab/config.toml").read_text()
    assert doctor.returncode == 0, doctor.stdout
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["changes"] == []
    assert (len(kaneo.changes()), len(outline.changes())) == (kaneo_requests, outline_requests)


def test_only_gaps_are_filled_when_the_project_already_exists(tmp_path, kaneo, outline):
    project = kaneo.add_project("EX", ["to-do", "in-progress", "extra", "done"])
    kaneo.columns[project["id"]][-1]["isFinal"] = False
    kaneo.labels = [{"id": f"label-{name}", "name": name, "taskId": None} for name in expected.KANEO_LABELS[:7]]
    outline.add_collection("ex", ["spec"])
    repo = make_repo(tmp_path, kaneo, outline, project_id=project["id"], collection_id=next(iter(outline.collections)))

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 0, result.stderr
    assert kaneo.ordered(project["id"]) == [*expected.KANEO_COLUMNS, "extra"]
    assert kaneo.columns[project["id"]][3]["isFinal"] is True
    assert sorted(label["name"] for label in kaneo.labels) == sorted(expected.KANEO_LABELS)
    assert kaneo.deletes() == []
    assert kaneo.created_projects == 0
    assert outline.changes() == []


def test_collection_is_found_by_name_when_the_config_has_no_id(tmp_path, kaneo, outline):
    project = kaneo.add_project("EX", expected.KANEO_COLUMNS)
    collection = outline.add_collection("ex")
    repo = make_repo(tmp_path, kaneo, outline, project_id=project["id"])

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 0, result.stderr
    assert len(outline.collections) == 1
    assert [document["title"] for document in outline.documents[collection["id"]]] == ["spec"]
    assert config_of(repo)["outline"]["collection_id"] == collection["id"]


def test_project_is_found_by_slug_when_the_config_has_no_id(tmp_path, kaneo, outline):
    project = kaneo.add_project("EX", expected.KANEO_COLUMNS)
    repo = make_repo(tmp_path, kaneo, outline)

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 0, result.stderr
    assert kaneo.created_projects == 0
    assert config_of(repo)["kaneo"]["project_id"] == project["id"]


def test_rerun_makes_no_duplicate_when_outline_fails_after_the_project_is_created(tmp_path, kaneo, outline):
    outline.fail_once = ("POST", "/api/collections.create")
    repo = make_repo(tmp_path, kaneo, outline)

    first = rnfab(repo, "setup", "services")
    saved = config_of(repo)["kaneo"]["project_id"]
    second = rnfab(repo, "setup", "services")

    assert first.returncode == 1
    assert "Outline" in first.stderr
    assert saved == next(iter(kaneo.projects))
    assert second.returncode == 0, second.stderr
    assert len(kaneo.projects) == 1
    assert len(outline.collections) == 1
    assert sorted(label["name"] for label in kaneo.labels) == sorted(expected.KANEO_LABELS)


def test_nothing_is_sent_when_it_is_a_dry_run(tmp_path, kaneo, outline):
    repo = make_repo(tmp_path, kaneo, outline)
    before = (repo / ".rnfab/config.toml").read_text()

    result = rnfab(repo, "setup", "services", "--dry-run")

    assert result.returncode == 0, result.stderr
    changes = json.loads(result.stdout)["changes"]
    assert "create the Kaneo project EX" in changes
    planned = [change for change in changes if "column" in change]
    assert len(planned) == 1
    assert all(slug in planned[0] for slug in expected.KANEO_COLUMNS) and "delete its other default" in planned[0]
    assert len([change for change in changes if "label" in change]) == len(expected.KANEO_LABELS)
    assert "create the Outline collection ex" in changes
    assert "create the Outline spec folder" in changes
    assert kaneo.changes() == [] and outline.changes() == []
    assert (repo / ".rnfab/config.toml").read_text() == before

    real = rnfab(repo, "setup", "services")

    # The plan promised these columns and the cleanup of the defaults, and the real run does that.
    assert real.returncode == 0, real.stderr
    project = next(iter(kaneo.projects.values()))
    assert kaneo.ordered(project["id"]) == list(expected.KANEO_COLUMNS)
    assert [change for change in json.loads(real.stdout)["changes"] if "column" in change] == [
        "delete the default Kaneo column backlog"
    ]


def test_it_stops_and_names_the_id_when_the_config_has_a_project_the_service_lacks(tmp_path, kaneo, outline):
    repo = make_repo(tmp_path, kaneo, outline, project_id="project-gone")

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert "project-gone" in result.stderr
    assert kaneo.changes() == [] and outline.changes() == []


def test_it_stops_and_names_the_id_when_the_config_has_a_collection_the_service_lacks(tmp_path, kaneo, outline):
    project = kaneo.add_project("EX", expected.KANEO_COLUMNS)
    repo = make_repo(tmp_path, kaneo, outline, project_id=project["id"], collection_id="gone-collection")

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert "gone-collection" in result.stderr
    assert kaneo.changes() == [] and outline.changes() == []


def test_it_stops_when_a_new_project_has_no_workspace(tmp_path, kaneo, outline):
    repo = make_repo(tmp_path, kaneo, outline, workspace_id="")

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert "kaneo.workspace_id" in result.stderr
    assert kaneo.changes() == []


def test_it_stops_when_the_configured_workspace_is_not_the_projects(tmp_path, kaneo, outline):
    project = kaneo.add_project("EX", expected.KANEO_COLUMNS)
    repo = make_repo(tmp_path, kaneo, outline, project_id=project["id"], workspace_id="workspace-gone")

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert "workspace-gone" in result.stderr
    assert kaneo.changes() == [] and outline.changes() == []
    assert 'workspace_id = "workspace-gone"' in (repo / ".rnfab/config.toml").read_text()


def test_it_stops_when_the_workspace_to_search_for_the_project_does_not_exist(tmp_path, kaneo, outline):
    repo = make_repo(tmp_path, kaneo, outline, workspace_id="workspace-gone")

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert "workspace-gone" in result.stderr
    assert kaneo.changes() == [] and outline.changes() == []


def test_an_unrelated_toml_date_is_kept_when_setup_saves_the_ids(tmp_path, kaneo, outline):
    repo = make_repo(tmp_path, kaneo, outline)
    path = repo / ".rnfab/config.toml"
    path.write_text(path.read_text().replace("config_version = 1\n", "config_version = 1\nlast_update = 2026-01-01\n"))

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 0, result.stderr
    assert "last_update = 2026-01-01\n" in path.read_text()
    assert config_of(repo)["kaneo"]["project_id"] == next(iter(kaneo.projects))


def test_it_stops_when_the_configured_project_has_another_slug(tmp_path, kaneo, outline):
    other = kaneo.add_project("DIFFERENT", expected.KANEO_COLUMNS)
    repo = make_repo(tmp_path, kaneo, outline, project_id=other["id"])
    before = (repo / ".rnfab/config.toml").read_text()

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert "DIFFERENT" in result.stderr and "kaneo.project_slug" in result.stderr
    assert kaneo.changes() == [] and outline.changes() == []
    assert (repo / ".rnfab/config.toml").read_text() == before


@pytest.mark.parametrize(
    ("key", "old", "new"),
    [
        ("kaneo.project_id", 'project_id = ""', "project_id = 0"),
        ("kaneo.project_slug", 'project_slug = "EX"', "project_slug = 5"),
        ("kaneo.url", 'url = "{kaneo}"', "url = 7"),
        ("kaneo.workspace_id", 'workspace_id = "workspace-1"', "workspace_id = false"),
        ("outline.collection_id", 'collection_id = ""', "collection_id = []"),
        ("outline.url", 'url = "{outline}"', "url = 1.5"),
    ],
)
def test_it_stops_and_names_the_key_when_a_setting_is_not_a_string(tmp_path, kaneo, outline, key, old, new):
    repo = make_repo(tmp_path, kaneo, outline)
    path = repo / ".rnfab/config.toml"
    text = path.read_text()
    old = old.format(kaneo=kaneo.url, outline=outline.url)
    assert old in text
    path.write_text(text.replace(old, new))
    before = path.read_text()

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert key in result.stderr and "must be a string" in result.stderr
    assert kaneo.requests == [] and outline.requests == []
    assert path.read_text() == before


def test_it_stops_before_any_change_when_an_id_cannot_be_saved_in_a_dotted_key_config(tmp_path, kaneo, outline):
    repo = make_repo(tmp_path, kaneo, outline)
    path = repo / ".rnfab/config.toml"
    path.write_text(
        f"""\
config_version = 1
kaneo.project_id = ""
kaneo.project_slug = "EX"
kaneo.url = "{kaneo.url}"
kaneo.workspace_id = "{WORKSPACE_ID}"
outline.collection_id = ""
outline.url = "{outline.url}"
"""
    )
    before = path.read_text()

    dry = rnfab(repo, "setup", "services", "--dry-run")
    real = rnfab(repo, "setup", "services")

    for result in (dry, real):
        assert result.returncode == 1
        assert "kaneo.project_id" in result.stderr
    assert kaneo.changes() == [] and outline.changes() == []
    assert path.read_text() == before


@pytest.mark.parametrize("key", ["kaneo.project_slug", "kaneo.url", "outline.url", "kaneo.workspace_id"])
def test_it_stops_and_names_the_key_when_a_setting_is_blank(tmp_path, kaneo, outline, key):
    repo = make_repo(tmp_path, kaneo, outline)
    path = repo / ".rnfab/config.toml"
    name = key.split(".")[1]
    text = path.read_text()
    value = {"kaneo.project_slug": "EX", "kaneo.url": kaneo.url, "outline.url": outline.url}.get(key, WORKSPACE_ID)
    old = f'{name} = "{value}"'
    assert text.count(old) == 1
    path.write_text(text.replace(old, f'{name} = "  "'))
    before = path.read_text()

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 1
    assert key in result.stderr and "blank" in result.stderr
    assert kaneo.requests == [] and outline.requests == []
    assert path.read_text() == before


def test_the_developers_exported_keys_do_not_reach_the_services(tmp_path, kaneo, outline, monkeypatch):
    monkeypatch.setenv("KANEO_API_KEY", "real-kaneo-key")
    monkeypatch.setenv("OUTLINE_API_KEY", "real-outline-key")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://real.invalid")
    repo = make_repo(tmp_path, kaneo, outline)

    result = rnfab(repo, "setup", "services")

    assert result.returncode == 0, result.stderr
    environment = fake_environment()
    assert "DISCORD_WEBHOOK_URL" not in environment
    assert environment["KANEO_API_KEY"] == KANEO_KEY and environment["OUTLINE_API_KEY"] == OUTLINE_KEY
