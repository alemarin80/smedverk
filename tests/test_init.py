from smedverk.init import init


def test_init_creates_files_and_never_overwrites(tmp_path):
    done, skipped = init(tmp_path, "My product")
    assert "smedverk.toml" in done and "scripts/check_locks.py" in done and ".github/workflows/ci.yml" in done
    assert 'description = "My product"' in (tmp_path / "smedverk.toml").read_text()
    (tmp_path / "smedverk.toml").write_text("custom")
    done2, skipped2 = init(tmp_path)
    assert "smedverk.toml" in skipped2 and (tmp_path / "smedverk.toml").read_text() == "custom"


def test_generated_toml_loads(tmp_path):
    from smedverk.config import load
    init(tmp_path, "x")
    assert load(tmp_path).description == "x"


def test_init_gives_android_products_a_tall_robolectric_window_and_keeps_an_existing_one(tmp_path):
    done, _ = init(tmp_path, "x")
    props = tmp_path / "app/src/test/resources/robolectric.properties"
    assert "app/src/test/resources/robolectric.properties" in done
    assert "qualifiers=w411dp-h900dp" in props.read_text()
    props.write_text("qualifiers=w320dp-h470dp\n")
    _, skipped = init(tmp_path)
    assert "app/src/test/resources/robolectric.properties" in skipped and props.read_text() == "qualifiers=w320dp-h470dp\n"
