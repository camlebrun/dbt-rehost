from __future__ import annotations

import pytest

from dbt_portable.cli import build_parser


@pytest.mark.parametrize(
    "argv",
    [
        ["--project-dir", "/tmp/proj", "doctor"],
        ["doctor", "--project-dir", "/tmp/proj"],
    ],
    ids=["before-subcommand", "after-subcommand"],
)
def test_project_dir_resolves_regardless_of_position(argv):
    """Regression test: --project-dir before the subcommand used to be
    silently overwritten by the subparser's own `None` default, since both
    the top-level parser and every subparser share the same `project_dir`
    dest via the shared parent parser. Fixed with default=argparse.SUPPRESS."""
    args = build_parser().parse_args(argv)
    assert args.project_dir == "/tmp/proj"


def test_project_dir_omitted_has_no_attribute_default():
    args = build_parser().parse_args(["doctor"])
    assert getattr(args, "project_dir", None) is None


@pytest.mark.parametrize("command", ["analyze", "fix", "probe-types", "probe-functions", "doctor", "init"])
def test_every_subcommand_is_registered(command):
    args = build_parser().parse_args(
        [command, "--yes"] if command == "fix" else [command]
    )
    assert args.command == command


def test_dialects_list_subcommand():
    args = build_parser().parse_args(["dialects", "list"])
    assert args.command == "dialects"
    assert args.dialects_command == "list"
