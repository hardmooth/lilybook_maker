# -*- coding: utf-8 -*-
"""
tests for the image handling of lilybook-container, with a fake engine instead of podman or docker

The fake engine keeps the labels of its single image in a file and logs every call.
"""
import os
import shutil
import subprocess

import pytest

from conftest import MAKER_DIR

FAKE_ENGINE = r"""#!/usr/bin/env bash
state="$(dirname "$0")"
echo "$*" >> "$state/calls"
case "$1 $2" in
    "image inspect")
        [ -f "$state/labels" ] || exit 1
        [ "$3" = --format ] && cat "$state/labels"
        exit 0 ;;
    "build "*)
        label=$(printf '%s\n' "$@" | sed -n 's/^lilybook\.source=//p')
        printf '{"lilybook.source":"%s"}\n' "$label" > "$state/labels" ;;
    "run "*) ;;
esac
"""


@pytest.fixture
def maker( tmp_path):
    """a copy of the wrapper and the files it builds the image from, plus the fake engine"""
    maker = tmp_path / "maker"
    maker.mkdir()
    for name in ( "lilybook-container", "Containerfile", "lilybook", "lilybook.mk"):
        shutil.copy2( os.path.join( MAKER_DIR, name), maker / name)
    engine = tmp_path / "engine"
    engine.mkdir()
    (engine / "podman").write_text( FAKE_ENGINE)
    (engine / "podman").chmod( 0o755)
    return maker, engine


def run( maker, *args):
    maker_dir, engine = maker
    if (engine / "calls").exists():
        (engine / "calls").unlink()
    env = dict( os.environ, LILYBOOK_ENGINE = str( engine / "podman"))
    result = subprocess.run( [ str( maker_dir / "lilybook-container")] + list( args), cwd = str( maker_dir),
                             env = env, stdout = subprocess.PIPE, stderr = subprocess.STDOUT, text = True)
    assert result.returncode == 0, result.stdout
    builds = [ c for c in (engine / "calls").read_text().splitlines() if c.startswith( "build ")]
    return result.stdout, builds


def test_first_run_builds_the_image( maker):
    _, builds = run( maker, "help")

    assert len( builds) == 1


def test_unchanged_sources_reuse_the_image( maker):
    run( maker, "help")

    _, builds = run( maker, "help")

    assert builds == []


@pytest.mark.parametrize( "name", [ "Containerfile", "lilybook", "lilybook.mk"])
def test_changed_source_rebuilds_the_image( maker, name):
    run( maker, "help")
    with open( maker[0] / name, "a") as source:
        source.write( "\n# changed\n")

    output, builds = run( maker, "help")

    assert len( builds) == 1
    assert "changed since the image was built" in output
    _, builds = run( maker, "help")
    assert builds == []


def test_image_without_label_is_rebuilt( maker):
    # an image built by an older wrapper has no label lilybook.source
    (maker[1] / "labels").write_text( "null\n")

    _, builds = run( maker, "help")

    assert len( builds) == 1


def test_rebuild_option_always_builds( maker):
    run( maker, "help")

    _, builds = run( maker, "--rebuild", "help")

    assert len( builds) == 1


def test_cmd_wrapper_labels_the_image_and_compares_the_label():
    with open( os.path.join( MAKER_DIR, "lilybook-container.cmd"), newline = "") as cmd:
        text = cmd.read()

    assert "--label lilybook.source=%SOURCE%" in text
    assert 'findstr /c:"%SOURCE%"' in text
    assert "for %%F in (Containerfile lilybook lilybook.mk) do call :checksum" in text
