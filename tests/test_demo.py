import pytest

from email_gateway.archive import ArchiveReader
from email_gateway.demo import EMAILS, write_demo_archive


def test_demo_emails_go_through_the_rules(tmp_path):
    decisions = write_demo_archive(tmp_path / "demo.db")
    assert sum(decisions.values()) == len(EMAILS)
    reader = ArchiveReader(tmp_path / "demo.db")
    assert "[code removed]" in reader.get("d04")["body"]
    assert reader.get("d06") is None
    assert "Pickup code: 5821" in reader.get("d02")["body"]
    assert len(reader.thread("t-dinner")) == 3
    reader.close()


def test_demo_archive_is_never_written_into_an_existing_file(tmp_path):
    (tmp_path / "archive.db").touch()
    with pytest.raises(FileExistsError):
        write_demo_archive(tmp_path / "archive.db")
