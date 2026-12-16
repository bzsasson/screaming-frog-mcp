# -*- coding: utf-8 -*-
"""
Tests for delete_crawl().

SF's CLI has no delete option: `--delete-crawl` fails as an unrecognized
option while the launcher still exits 0. The old implementation trusted that
exit code and reported success for every crawl while deleting nothing. These
tests pin the replacement: delete the crawl's folder directly, and report
success only once the folder is verified gone.

Run with: uv run python -m pytest tests/test_delete_crawl.py -v
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import screaming_frog_mcp.server as server
from screaming_frog_mcp.server import delete_crawl

DB_ID = "6d369612-d9d7-475a-a5b2-d98642ca89f8"
OTHER_ID = "30693f71-e815-4402-b59b-917b5310df9d"


def make_crawl(data_dir: Path, db_id: str, marker: str = "DbSeoSpiderFileKey") -> Path:
    """Build a folder shaped like a real SF crawl database."""
    folder = data_dir / db_id
    (folder / f"results_{db_id[:8]}").mkdir(parents=True)
    (folder / f"results_{db_id[:8]}" / "seg0.dat").write_bytes(b"x" * 2048)
    (folder / "serialised_data").write_bytes(b"y" * 1024)
    (folder / "sf_project_lock").write_bytes(b"")
    if marker:
        (folder / marker).write_bytes(b"k")
    return folder


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "ProjectInstanceData"
    d.mkdir()
    (d / "DO_NOT_MODIFY_THESE_FILES.txt").write_text("sf notice")
    monkeypatch.setattr(server, "SF_DATA_DIR", d)
    monkeypatch.setattr(server, "_sf_gui_is_running", lambda: False)
    return d


class TestDeleteCrawl:

    def test_removes_the_crawl_folder_and_reports_freed_space(self, data_dir):
        folder = make_crawl(data_dir, DB_ID)
        result = delete_crawl(DB_ID)
        assert not folder.exists()
        assert result.startswith(f"Crawl {DB_ID} deleted.")
        assert "Freed" in result

    def test_leaves_other_crawls_and_sf_notice_alone(self, data_dir):
        make_crawl(data_dir, DB_ID)
        other = make_crawl(data_dir, OTHER_ID)
        delete_crawl(DB_ID)
        assert other.exists()
        assert (data_dir / "DO_NOT_MODIFY_THESE_FILES.txt").exists()

    def test_never_calls_the_nonexistent_cli_delete_option(self, data_dir):
        make_crawl(data_dir, DB_ID)
        with patch("screaming_frog_mcp.server.subprocess.run") as mock_run:
            delete_crawl(DB_ID)
        for call in mock_run.call_args_list:
            assert "--delete-crawl" not in call.args[0]

    def test_unknown_id_is_an_error_not_a_success(self, data_dir):
        result = delete_crawl(DB_ID)
        assert result.startswith("ERROR")
        assert "No crawl" in result

    def test_invalid_id_is_rejected(self, data_dir):
        assert delete_crawl("../../etc").startswith("ERROR")
        assert delete_crawl("").startswith("ERROR")

    def test_refuses_while_sf_is_running(self, data_dir, monkeypatch):
        folder = make_crawl(data_dir, DB_ID)
        monkeypatch.setattr(server, "_sf_gui_is_running", lambda: True)
        assert delete_crawl(DB_ID) == server.SF_GUI_WARNING
        assert folder.exists()

    def test_refuses_a_folder_that_is_not_a_crawl_database(self, data_dir):
        folder = data_dir / DB_ID
        folder.mkdir()
        (folder / "notes.txt").write_text("not sf data")
        result = delete_crawl(DB_ID)
        assert result.startswith("ERROR")
        assert folder.exists()

    def test_accepts_a_crawl_identified_only_by_its_results_folder(self, data_dir):
        folder = make_crawl(data_dir, DB_ID, marker=None)
        assert delete_crawl(DB_ID).startswith(f"Crawl {DB_ID} deleted.")
        assert not folder.exists()

    def test_refuses_a_symlinked_crawl_folder(self, data_dir, tmp_path):
        outside = make_crawl(tmp_path / "elsewhere", DB_ID)
        (data_dir / DB_ID).symlink_to(outside)
        result = delete_crawl(DB_ID)
        assert result.startswith("ERROR")
        assert outside.exists()

    def test_reports_error_when_rmtree_raises(self, data_dir):
        folder = make_crawl(data_dir, DB_ID)
        with patch("screaming_frog_mcp.server.shutil.rmtree", side_effect=PermissionError("denied")):
            result = delete_crawl(DB_ID)
        assert result.startswith("ERROR")
        assert "PermissionError" in result
        assert folder.exists()

    def test_never_reports_success_while_the_folder_still_exists(self, data_dir):
        """The original bug: a delete that silently does nothing must not say 'deleted'."""
        folder = make_crawl(data_dir, DB_ID)
        with patch("screaming_frog_mcp.server.shutil.rmtree", return_value=None):
            result = delete_crawl(DB_ID)
        assert folder.exists()
        assert result.startswith("ERROR")
        assert "still on disk" in result
