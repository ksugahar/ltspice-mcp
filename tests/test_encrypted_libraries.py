"""An encrypted library is handed on as it is, and its blob is not linted."""

from pathlib import Path

import pytest

from ltspice_mcp.lib.deck_staging import stage_deck
from ltspice_mcp.lib.library_parser import ENCRYPTED_MODEL_TYPE, parse_library_file
from ltspice_mcp.lib.lint_rules import lint_deck

#: Bytes that read as cards and values when they are taken for text.
_BLOB = b"\r\n\x85X1 a b nothing\r\n.include nofile.lib\r\nR1 a b 6\xc2\xc7\r\n\xb5\x1a"
_OPENINGS = (b"\r\n<Binary File>\r\n", b"* LTspice Encrypted File\r\n*\r\n")


@pytest.mark.parametrize("opening", _OPENINGS)
def test_an_encrypted_library_is_staged_whole_and_not_linted(tmp_path: Path, opening: bytes):
    library = tmp_path / "PART.sub"
    library.write_bytes(opening + _BLOB)
    deck = tmp_path / "t.cir"
    deck.write_text("* t\nV1 in 0 5\nR1 in k 1k\nXU1 k 0 PART\n.lib PART.sub\n.op\n.end\n")
    staged = stage_deck(deck, tmp_path / "staged", [tmp_path], origin=deck, dialect="ltspice")
    (included,) = staged.includes
    assert included.staged_path.read_bytes() == opening + _BLOB
    findings = lint_deck(
        staged.text,
        staged.staged_deck,
        "ltspice",
        None,
        includes=[(included.staged_path, included.text, included.codec)],
    )
    assert [f["rule_id"] for f in findings if f["severity"] == "error"] == []
    (entry,) = parse_library_file(library).models
    assert entry.model_type == ENCRYPTED_MODEL_TYPE
