from __future__ import annotations

import pytest

from dbt_portable.cli import build_parser, main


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


@pytest.mark.parametrize(
    "argv",
    [
        ["analyze"],
        ["coexist", "--yes"],
        ["migrate", "--target", "duckdb", "--dry-run"],
        ["diff", "--out", "x.md"],
        ["verify"],
        ["probe-types"],
        ["probe-functions"],
        ["doctor"],
        ["init"],
    ],
    ids=lambda argv: argv[0],
)
def test_every_subcommand_is_registered(argv):
    assert build_parser().parse_args(argv).command == argv[0]


def test_dialects_list_subcommand():
    args = build_parser().parse_args(["dialects", "list"])
    assert args.command == "dialects"
    assert args.dialects_command == "list"


def test_the_old_command_says_what_replaced_it(capsys):
    assert main(["--project-dir", "fix", "fix", "--hybrid"]) == 2
    assert "migrate --target" in " ".join(capsys.readouterr().err.split())


def test_rewriting_qualify_is_an_option_of_coexist(capsys):
    assert not build_parser().parse_args(["coexist", "--yes"]).rewrite_qualify
    assert build_parser().parse_args(["coexist", "--yes", "--rewrite-qualify"]).rewrite_qualify
    assert build_parser().parse_args(["diff", "--out", "x.md", "--rewrite-qualify"]).rewrite_qualify
    with pytest.raises(SystemExit):
        main(["diff", "--out", "x.md", "--mode", "migrate", "--rewrite-qualify"])
    assert "migrate already rewrites QUALIFY" in " ".join(capsys.readouterr().err.split())
