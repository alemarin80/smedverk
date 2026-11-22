from pathlib import Path

from smedverk import products


def _product(d: Path) -> Path:
    d.mkdir(parents=True)
    (d / "smedverk.toml").write_text("")
    return d


def test_registered_product_is_listed_wherever_it_lives(tmp_path, monkeypatch):
    monkeypatch.setenv("SMEDVERK_PRODUCTS_FILE", str(tmp_path / "reg.json"))
    far = _product(tmp_path / "elsewhere" / "deep" / "app")
    products.register(far)
    products.register(far)                                        # twice: stored once
    assert products.listing(tmp_path / "x" / "factory") == [far.resolve()]


def test_folders_next_to_the_factory_count_without_registration(tmp_path, monkeypatch):
    monkeypatch.setenv("SMEDVERK_PRODUCTS_FILE", str(tmp_path / "reg.json"))
    side = _product(tmp_path / "work" / "sindri")
    (tmp_path / "work" / "notes").mkdir()                         # no smedverk.toml: not a product
    assert products.listing(tmp_path / "work" / "smedverk") == [side.resolve()]


def test_stale_entries_and_non_products_are_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("SMEDVERK_PRODUCTS_FILE", str(tmp_path / "reg.json"))
    gone = _product(tmp_path / "gone")
    products.register(gone)
    (gone / "smedverk.toml").unlink()
    products.register(tmp_path)                                   # no smedverk.toml: not registered
    assert products.listing(tmp_path / "a" / "b") == []


def test_broken_registry_file_is_ignored(tmp_path, monkeypatch):
    f = tmp_path / "reg.json"
    f.write_text("{not json")
    monkeypatch.setenv("SMEDVERK_PRODUCTS_FILE", str(f))
    assert products.listing(tmp_path / "a" / "b") == []
