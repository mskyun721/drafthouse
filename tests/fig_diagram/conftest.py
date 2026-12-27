import pytest


@pytest.fixture(autouse=True)
def empty_home(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.fixture(autouse=True)
def plain_host(monkeypatch):
    # 화면 유무와 실행 계정에 따라 결과가 달라지지 않도록 고정. 다른 경우는 테스트가 직접 바꿈
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr("os.geteuid", lambda: 1000, raising=False)
