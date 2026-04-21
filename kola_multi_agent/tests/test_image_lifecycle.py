"""Tests for image file lifecycle: unique filenames prevent overwrites."""
from __future__ import annotations

import pytest
from pathlib import Path

from kola_multi_agent.agents.artist_agent import ArtistAgent


@pytest.fixture
def artist():
    return ArtistAgent()


class TestRenameToUnique:
    def test_renames_files_with_timestamp(self, artist, tmp_path):
        # Create fake downloaded files
        f1 = tmp_path / "ai-image-01.jpg"
        f2 = tmp_path / "ai-image-02.jpg"
        f1.write_bytes(b"\xff\xd8fake-jpg-1")
        f2.write_bytes(b"\xff\xd8fake-jpg-2")

        result = artist._rename_to_unique([str(f1), str(f2)])

        assert len(result) == 2
        # Original files should no longer exist
        assert not f1.exists()
        assert not f2.exists()
        # New files should exist with kola- prefix
        for p in result:
            assert Path(p).exists()
            assert "kola-" in Path(p).name
            assert Path(p).suffix == ".jpg"

    def test_preserves_file_content(self, artist, tmp_path):
        content = b"\xff\xd8test-content-12345"
        f = tmp_path / "ai-image-01.jpg"
        f.write_bytes(content)

        result = artist._rename_to_unique([str(f)])
        assert Path(result[0]).read_bytes() == content

    def test_skips_missing_files(self, artist, tmp_path):
        missing = tmp_path / "ai-image-99.jpg"
        result = artist._rename_to_unique([str(missing)])
        assert result == []

    def test_sequential_runs_no_overwrite(self, artist, tmp_path):
        """Two runs should produce different filenames."""
        import time

        f1 = tmp_path / "ai-image-01.jpg"
        f1.write_bytes(b"run1")
        result1 = artist._rename_to_unique([str(f1)])

        # Simulate second run (re-create same filename)
        time.sleep(1.1)  # Ensure different timestamp
        f1.write_bytes(b"run2")
        result2 = artist._rename_to_unique([str(f1)])

        assert result1[0] != result2[0]
        assert Path(result1[0]).exists()
        assert Path(result2[0]).exists()
        assert Path(result1[0]).read_bytes() == b"run1"
        assert Path(result2[0]).read_bytes() == b"run2"
