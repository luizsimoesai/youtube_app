import json
from datetime import date

from app.output import get_outputs_root, slugify, write_output_folder

TODAY = date(2026, 11, 19)


def video(vid="abc123", title="Hello World", upload_date="20260102", **kw):
    v = {"id": vid, "title": title, "description": "desc", "upload_date": upload_date,
         "url": f"https://youtu.be/{vid}", "transcript": "transcript text",
         "transcript_language": "pt", "transcript_status": "ok"}
    v.update(kw)
    return v


def test_slugify_strips_accents_and_symbols():
    assert slugify("Héllo, Wörld! Çà") == "hello-world-ca"


def test_slugify_blocks_path_traversal():
    s = slugify("../../etc/passwd")
    assert "/" not in s and "." not in s and s


def test_slugify_empty_and_emoji_only_fallback():
    assert slugify("") == "untitled"
    assert slugify("🎉🎉") == "untitled"


def test_slugify_truncates():
    s = slugify("a" * 200, max_len=60)
    assert len(s) <= 60
    assert not slugify("abc " * 30, max_len=10).endswith("-")


def test_write_output_folder_creates_expected_files(tmp_path):
    vids = [video("a1", "Primeiro"), video("b2", "Segundo", transcript_status="unavailable", transcript="")]
    folder = write_output_folder(tmp_path, "My Channel", vids, TODAY)
    assert folder.name == "my-channel_2026-11-19"
    names = sorted(p.name for p in folder.iterdir())
    assert "index.md" in names and "videos.json" in names and "videos.csv" in names
    md = [n for n in names if n.endswith(".md") and n != "index.md"]
    assert sorted(md) == ["2026-01-02_primeiro_a1.md", "2026-01-02_segundo_b2.md"]
    index = (folder / "index.md").read_text(encoding="utf-8")
    for n in md:
        assert n in index
    assert json.loads((folder / "videos.json").read_text(encoding="utf-8"))[0]["id"] == "a1"
    assert "no transcript available" in (folder / "2026-01-02_segundo_b2.md").read_text(encoding="utf-8")
    assert "transcript text" in (folder / "2026-01-02_primeiro_a1.md").read_text(encoding="utf-8")


def test_write_output_folder_collision_adds_suffix(tmp_path):
    f1 = write_output_folder(tmp_path, "X", [video()], TODAY)
    f2 = write_output_folder(tmp_path, "X", [video()], TODAY)
    f3 = write_output_folder(tmp_path, "X", [video()], TODAY)
    assert [f.name for f in (f1, f2, f3)] == ["x_2026-11-19", "x_2026-11-19-2", "x_2026-11-19-3"]


def test_write_output_folder_same_title_two_videos_distinct_files(tmp_path):
    folder = write_output_folder(tmp_path, "X", [video("id1"), video("id2")], TODAY)
    assert len([p for p in folder.glob("*.md") if p.name != "index.md"]) == 2


def test_write_output_folder_never_writes_outside_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    hostile = "../../evil/../x"
    vids = [video("../../pwn", hostile, upload_date="../../2026")]
    folder = write_output_folder(root, hostile, vids, TODAY)
    base = folder.resolve()
    assert base.parent == root.resolve()
    for p in folder.rglob("*"):
        assert p.resolve().is_relative_to(base)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["root"]
    assert [p.name for p in root.iterdir()] == [folder.name]


def test_get_outputs_root_respects_env(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path / "o"))
    assert get_outputs_root() == tmp_path / "o"
    monkeypatch.delenv("OUTPUTS_DIR")
    assert get_outputs_root().name == "outputs"


def test_write_output_folder_ids_differing_only_by_case_get_distinct_files(tmp_path):
    folder = write_output_folder(tmp_path, "X", [video("AbC"), video("abc")], TODAY)
    names = [p.name.lower() for p in folder.glob("*.md") if p.name != "index.md"]
    assert len(names) == 2 and len(set(names)) == 2


def test_index_lists_skipped_videos_with_links(tmp_path):
    skipped = [{"id": "priv1", "url": "https://www.youtube.com/watch?v=priv1"}]
    folder = write_output_folder(tmp_path, "List", [video()], date(2026, 1, 2), skipped=skipped)

    index = (folder / "index.md").read_text(encoding="utf-8")
    assert "Skipped videos" in index
    assert "https://www.youtube.com/watch?v=priv1" in index


def test_index_has_no_skipped_section_when_nothing_was_skipped(tmp_path):
    folder = write_output_folder(tmp_path, "List", [video()], date(2026, 1, 2))

    assert "Skipped" not in (folder / "index.md").read_text(encoding="utf-8")
