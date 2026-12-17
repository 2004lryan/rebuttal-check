"""Command line: output formats and exit codes."""

import json

from rebuttal_check.cli import main


def test_text_output_and_exit_code(files, capsys):
    code = main([str(files["md"]), "--revised", str(files["tex"]), str(files["pdf"])])
    out = capsys.readouterr().out
    assert code == 1
    assert "8 item(s), 2 ok, 5 failed, 1 not checkable" in out
    for status in ("WORDING DIFFERS", "MISSING", "OLD TEXT STILL PRESENT", "WRONG PAGE", "NO RESPONSE",
                   "not checkable"):
        assert status in out


def test_json_output(files, capsys):
    code = main([str(files["latex"]), "-r", str(files["pdf"]), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert code == 1
    assert data["summary"] == {"items": 7, "failed": 5, "no_response": 1, "missing": 1, "old_text_present": 1,
                               "wrong_page": 1, "wording_differs": 1, "not_checkable": 1, "ok": 1}
    first = data["items"][0]
    assert first["status"] == "ok"
    assert first["quotes"][0]["how"] == "macro \\revised"
    assert first["findings"][0]["pages"] == [1]


def test_markdown_output_to_file(files, tmp_path, capsys):
    out = tmp_path / "report.md"
    main([str(files["md"]), "-r", str(files["pdf"]), "-f", "markdown", "-o", str(out)])
    assert capsys.readouterr().out == ""
    text = out.read_text(encoding="utf-8")
    assert text.splitlines()[2] == "| # | Item | Letter line | Status | Details |"
    assert "| **wrong page** |" in text


def test_all_ok_exits_zero_and_strict(files, tmp_path, capsys):
    letter = tmp_path / "ok.md"
    letter.write_text("""### Comment 1
> C.

Response: The sentence now reads "Tree canopy cover reduced the night-time temperature excess."

### Comment 2
> C.

Response: Thank you, we agree.
""", encoding="utf-8")
    assert main([str(letter), "-r", str(files["tex"])]) == 0
    assert main([str(letter), "-r", str(files["tex"]), "--strict"]) == 1
    capsys.readouterr()


def test_parse_only(files, capsys):
    assert main([str(files["md"]), "--parse-only"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["format"] == "markdown"
    assert len(data["items"]) == 8


def test_input_errors(files, tmp_path, capsys):
    empty = tmp_path / "empty.md"
    empty.write_text("Dear editor, thank you.\n", encoding="utf-8")
    assert main([str(empty), "-r", str(files["tex"])]) == 2
    assert "no reviewer comments found" in capsys.readouterr().err
    assert main([str(files["md"])]) == 2
    assert main([str(tmp_path / "missing.md"), "-r", str(files["tex"])]) == 2
    assert main([str(files["md"]), "-r", str(tmp_path / "missing.pdf")]) == 2
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    assert main([str(files["md"]), "-r", str(broken)]) == 2
    capsys.readouterr()


def test_letter_format_override(files, tmp_path, capsys):
    txt = tmp_path / "letter.txt"
    txt.write_text(files["latex"].read_text(encoding="utf-8"), encoding="utf-8")
    assert main([str(txt), "--letter-format", "latex", "-r", str(files["pdf"]), "-f", "json"]) == 1
    assert json.loads(capsys.readouterr().out)["summary"]["items"] == 7
