"""`write_file_atomically`: a file written whole, with no predictable or stray temporary file."""

import os
import stat

import pytest

from rnfab import atomic_write
from rnfab.atomic_write import write_file_atomically


def test_the_file_is_written_with_the_mode_when_it_is_new(tmp_path):
    path = tmp_path / "folder/new.txt"

    write_file_atomically(path, b"text", mode=0o600)

    assert path.read_bytes() == b"text"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [entry.name for entry in path.parent.iterdir()] == ["new.txt"]


def test_the_permissions_stay_when_the_file_exists(tmp_path):
    path = tmp_path / "script.sh"
    path.write_bytes(b"old")
    path.chmod(0o750)

    write_file_atomically(path, b"new", mode=0o600)

    assert path.read_bytes() == b"new"
    assert stat.S_IMODE(path.stat().st_mode) == 0o750


def test_a_file_with_the_old_temporary_name_is_untouched_when_it_exists(tmp_path):
    path = tmp_path / "config.toml"
    bystander = tmp_path / "config.toml.rnfab-tmp"
    bystander.write_bytes(b"precious")
    target = tmp_path / "elsewhere.txt"
    target.write_bytes(b"outside")
    link = tmp_path / ".config.toml.tmp"
    link.symlink_to(target)

    write_file_atomically(path, b"new")

    assert bystander.read_bytes() == b"precious"
    assert target.read_bytes() == b"outside"
    assert path.read_bytes() == b"new"


def test_the_old_content_stays_and_no_temporary_file_is_left_when_the_replace_fails(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_bytes(b"old")

    def fail(source, destination):
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="replace failed"):
        write_file_atomically(path, b"new")

    assert path.read_bytes() == b"old"
    assert [entry.name for entry in tmp_path.iterdir()] == ["config.toml"]


def test_the_module_has_no_fixed_temporary_name():
    assert "rnfab-tmp" not in open(atomic_write.__file__).read()
