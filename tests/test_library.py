"""Files in the unit folders, without the web."""

import pytest

from exam_desk import library


@pytest.fixture
def sources(tmp_path):
    folder = tmp_path / "EX101T" / "unit-1"
    folder.mkdir(parents=True)
    return tmp_path


def test_the_folder_comes_from_code_and_number():
    assert library.unit_folder("EX101T", 2) == "EX101T/unit-2"
    for code in (None, "", "../x", "a/b", "a b"):
        assert library.unit_folder(code, 2) is None


@pytest.mark.parametrize("name", ["a.pdf", "Unit 1 – é (final).pdf", "நோட்ஸ்.jpg"])
def test_ordinary_names_are_fine(name):
    library.check_name(name)


@pytest.mark.parametrize("name", [
    "", ".", "..", ".env", "a/b.pdf", "a\\b.pdf", "../a.pdf", "a:b.pdf", "con.pdf", "NUL", "a.pdf ",
    "a.", "a\n.pdf", "a?.pdf", "x" * 201])
def test_names_that_could_do_harm_are_refused(name):
    with pytest.raises(library.LibraryError):
        library.check_name(name)


def test_saving_keeps_name_and_content(sources):
    import io

    path = library.save(sources, "EX101T/unit-1", "My notes.pdf", io.BytesIO(b"one"))
    assert path == "EX101T/unit-1/My notes.pdf"
    assert (sources / path).read_bytes() == b"one"
    # The same file again is fine, a different one with that name is not.
    library.save(sources, "EX101T/unit-1", "My notes.pdf", io.BytesIO(b"one"))
    with pytest.raises(library.LibraryError, match="already"):
        library.save(sources, "EX101T/unit-1", "My notes.pdf", io.BytesIO(b"two"))
    assert (sources / path).read_bytes() == b"one"
    assert [p.name for p in (sources / "EX101T" / "unit-1").iterdir()] == ["My notes.pdf"]


def test_new_files_leaves_out_known_and_system_files(sources):
    folder = sources / "EX101T" / "unit-1"
    (folder / "scans").mkdir()
    for name in ("a.pdf", "b.pdf", "scans/c.jpg", "summary.md", "Formulas 1.md", ".hidden",
                 "~$b.docx", "Thumbs.db", "x.part"):
        (folder / name).write_text("x")
    new, texts = library.look(sources, "EX101T/unit-1", {"EX101T/unit-1/a.pdf"})
    assert new == ["EX101T/unit-1/b.pdf", "EX101T/unit-1/scans/c.jpg"]
    assert texts == ["EX101T/unit-1/Formulas 1.md", "EX101T/unit-1/summary.md"]
    assert library.look(sources, "EX101T/unit-9", set()) == ([], [])


def test_only_files_inside_the_sources_folder_can_be_opened(sources, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.txt"
    outside.write_text("secret")
    (sources / "link.txt").symlink_to(outside)
    (sources / "a.txt").write_text("a")
    assert library.find(sources, "a.txt") == (sources / "a.txt").resolve()
    for path in ("link.txt", "../secret.txt", str(outside), "none.txt", "EX101T"):
        assert library.find(sources, path) is None


@pytest.mark.parametrize("name, kind, inline", [
    ("a.PDF", "application/pdf", True), ("a.jpg", "image/jpeg", True),
    ("a.md", "text/plain; charset=utf-8", True), ("a.html", "application/octet-stream", False),
    ("a.svg", "application/octet-stream", False), ("a", "application/octet-stream", False)])
def test_only_harmless_kinds_open_in_the_browser(name, kind, inline):
    assert library.how_to_serve(name) == (kind, inline)


@pytest.mark.parametrize("url", ["https://visualgo.net/en", "http://example.com/a?b=c"])
def test_web_addresses(url):
    assert library.check_url(f" {url} ") == url


@pytest.mark.parametrize("url", ["", "visualgo.net", "javascript:alert(1)", "file:///etc/passwd",
                                 "https://", "https://a b", "data:text/html,x"])
def test_other_addresses_are_refused(url):
    with pytest.raises(library.LibraryError):
        library.check_url(url)
