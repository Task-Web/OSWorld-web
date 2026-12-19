def test_pdf_hyperlink_actions_are_available_to_reviewers(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import json
    from pypdf import PdfWriter
    from pypdf.annotations import Link
    from reviewsphere_web import artifacts

    url = "https://example.test/presentation/d/private-notes/edit"
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.add_annotation(0, Link(rect=(10, 10, 80, 30), url=url))
    writer.write(tmp_path / "paper.pdf")

    def renderer(*args, **kwargs):
        (tmp_path / "paper-images/page-1.png").write_bytes(b"fixture-image")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(artifacts.subprocess, "run", renderer)
    assert artifacts.render(tmp_path) == 1
    assert json.loads((tmp_path / "paper-links.json").read_text()) == [
        {"page": 1, "url": url}
    ]
    evidence = artifacts.Evidence(tmp_path)
    assert "current/paper-links" in evidence.listing()
