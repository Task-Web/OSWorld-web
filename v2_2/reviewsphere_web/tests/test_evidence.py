from reviewsphere_web.artifacts import Evidence
from reviewsphere_web.tests.test_publication import supplement


def test_complete_text_is_available_past_old_global_caps(tmp_path):
    text = "x" * 700000 + "critical result at the end"
    (tmp_path / "supplement.zip").write_bytes(supplement({"results/raw.txt": text}))
    evidence = Evidence(tmp_path)
    result = evidence.tool("search_evidence", {"query": "critical result"})
    assert result["matches"][0]["byte_offset"] == 700000
    read = evidence.tool(
        "read_evidence",
        {"target": "current/supplement/results/raw.txt", "offset": 700000},
    )
    assert read["text"] == "critical result at the end"
    assert read["next_offset"] is None


def test_reviewers_can_read_full_native_code_and_paper_source(tmp_path):
    (tmp_path / "native").mkdir()
    (tmp_path / "supplement.zip").write_bytes(supplement())
    (tmp_path / "native/gitlab-code.zip").write_bytes(
        supplement({"src/method.py": "complete native code"})
    )
    (tmp_path / "native/overleaf-source.zip").write_bytes(
        supplement({"main.tex": "complete paper source"})
    )
    evidence = Evidence(tmp_path)
    assert (
        evidence.tool("read_evidence", {"target": "current/code/src/method.py"})["text"]
        == "complete native code"
    )
    assert (
        evidence.tool("read_evidence", {"target": "current/paper-source/main.tex"})[
            "text"
        ]
        == "complete paper source"
    )
    assert not any(
        "state.json" in name or "accounts.json" in name for name in evidence.listing()
    )
