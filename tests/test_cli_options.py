from __future__ import annotations

from c2a.cli import _parser
from c2a.i18n import language_context


def test_engine_and_refactor_cli_options_remain_public_and_document_current_support() -> None:
    with language_context("en"):
        parser = _parser()
        build_parser = parser._subparsers._group_actions[0].choices["build"]
        help_text = build_parser.format_help()
    assert "--engine {c,d1,d2,d3}" in help_text
    assert "--refactor {none}" in help_text
    assert "Use --engine c until P1-6 is complete" in help_text
    assert "The only currently supported --refactor value is none" in help_text
