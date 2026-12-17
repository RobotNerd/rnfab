"""Loading .rnfab/config.toml from the repo root."""

import pytest

from rnfab.config import SUPPORTED_CONFIG_VERSION, ConfigError, load_config

VALID_CONFIG = """\
config_version = 1

[kaneo]
project_slug = "EX"
"""


def make_repo(tmp_path, config_text=None, folder=".rnfab"):
    (tmp_path / ".git").mkdir()
    if config_text is not None:
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "config.toml").write_text(config_text)
    return tmp_path


def test_config_loads_when_every_required_key_is_present(tmp_path):
    repo = make_repo(tmp_path, VALID_CONFIG)

    config = load_config(repo)

    assert config["kaneo"]["project_slug"] == "EX"


def test_config_loads_when_started_from_a_subdirectory(tmp_path):
    repo = make_repo(tmp_path, VALID_CONFIG)
    subdirectory = repo / "skills/some-skill"
    subdirectory.mkdir(parents=True)

    assert load_config(subdirectory)["kaneo"]["project_slug"] == "EX"


def test_error_names_the_expected_path_when_config_is_missing(tmp_path):
    repo = make_repo(tmp_path)

    with pytest.raises(ConfigError) as error:
        load_config(repo)

    assert ".rnfab/config.toml" in str(error.value)


def test_error_names_the_key_when_a_required_key_is_missing(tmp_path):
    repo = make_repo(tmp_path, VALID_CONFIG.replace("config_version = 1\n", ""))

    with pytest.raises(ConfigError) as error:
        load_config(repo)

    assert "config_version" in str(error.value)


def test_error_names_the_supported_version_when_config_version_is_unknown(tmp_path):
    repo = make_repo(tmp_path, VALID_CONFIG.replace("config_version = 1", "config_version = 99"))

    with pytest.raises(ConfigError) as error:
        load_config(repo)

    message = str(error.value)
    assert "99" in message
    assert f"config_version {SUPPORTED_CONFIG_VERSION}" in message


def test_config_loads_from_the_old_folder_when_it_is_the_only_one(tmp_path):
    repo = make_repo(tmp_path, VALID_CONFIG, folder=".sdlc")

    assert load_config(repo)["kaneo"]["project_slug"] == "EX"


def test_new_folder_wins_when_both_folders_have_a_config(tmp_path):
    repo = make_repo(tmp_path, VALID_CONFIG.replace("EX", "OLD"), folder=".sdlc")
    (repo / ".rnfab").mkdir()
    (repo / ".rnfab/config.toml").write_text(VALID_CONFIG.replace("EX", "NEW"))

    assert load_config(repo)["kaneo"]["project_slug"] == "NEW"


def test_error_names_the_file_when_config_is_not_valid_toml(tmp_path):
    repo = make_repo(tmp_path, "config_version = = 1\n")

    with pytest.raises(ConfigError) as error:
        load_config(repo)

    assert ".rnfab/config.toml" in str(error.value)


def test_error_says_so_when_not_inside_a_git_repo(tmp_path):
    with pytest.raises(ConfigError) as error:
        load_config(tmp_path)

    assert "git repository" in str(error.value)


def test_repo_config_has_no_evals_or_critic_table():
    config = load_config()

    assert "evals" not in config
    assert "critic" not in config
