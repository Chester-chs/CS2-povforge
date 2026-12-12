import pytest


@pytest.fixture(autouse=True)
def isolate_installed_version(monkeypatch):
    """Updates to test folders must leave the real Windows installation alone."""
    from povforge import selfupdate

    monkeypatch.setattr(selfupdate, "UNINSTALL_KEY", "")


@pytest.fixture(autouse=True)
def close_reference_libraries(monkeypatch):
    """An App made by a test owns a temporary folder for reference previews. Left
    to the garbage collector it is removed at some later moment with a
    ResourceWarning, which fails whichever test treats warnings as errors and
    happens to be running then. Close every one with the test that made it."""
    from povforge.gui import server
    made = []
    create = server.ReferenceLibrary.__init__

    def tracked(self, *args, **kwargs):
        create(self, *args, **kwargs)
        made.append(self)

    monkeypatch.setattr(server.ReferenceLibrary, "__init__", tracked)
    yield
    for library in made:
        library.close()
