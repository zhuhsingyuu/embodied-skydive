import pytest

from scripts.storage import episode_sizes


def test_projection_skips_incomplete_runs_and_symlinks(tmp_path):
    batch = tmp_path / "sample"
    complete = batch / "a"
    complete.mkdir(parents=True)
    (complete / "result.json").write_text("{}")
    (complete / "frames").mkdir()
    (complete / "frames" / "example").write_bytes(b". " * 8192)
    before = episode_sizes(batch)
    assert len(before) == 1 and before[0] >= 16386
    (batch / "incomplete").mkdir()
    (batch / "linked").symlink_to(complete, target_is_directory=True)
    (complete / "alias").symlink_to(complete / "frames" / "example")
    assert episode_sizes(batch) == before


def test_empty_sample(tmp_path):
    with pytest.raises(ValueError, match="No completed"):
        episode_sizes(tmp_path)
