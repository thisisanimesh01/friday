from friday.sandbox import file_manager
from friday.security import privacy_guard


def test_create_read_and_preserve_file_when_removal_is_unavailable(tmp_path, monkeypatch):
    workspace = tmp_path.resolve() / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", workspace)

    assert "created" in file_manager.create_file("demo.txt", "hello friday").lower()
    assert file_manager.read_file("demo.txt") == "hello friday"
    assert "demo.txt" in file_manager.list_files()

    assert "unavailable" in file_manager.delete_file("demo.txt", confirm=True).lower()
    assert "unavailable" in file_manager.empty_trash().lower()
    assert file_manager.read_file("demo.txt") == "hello friday"
