import pytest

from othermansync.cli import main


def test_directory_is_required(capsys):
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2
    assert "directory is required" in capsys.readouterr().err
