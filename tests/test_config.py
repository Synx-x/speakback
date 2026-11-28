import pytest

from speakback import config


@pytest.fixture(autouse=True)
def config_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    return tmp_path


def test_missing_file_gives_defaults():
    values, error = config.load()
    assert values == config.DEFAULTS
    assert error is None


def test_invalid_toml_gives_defaults_and_error():
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("muted = [unclosed")
    values, error = config.load()
    assert values == config.DEFAULTS
    assert error and "config.toml" in error


def test_set_writes_and_load_reads_back():
    config.set_value("speed", "1.25")
    config.set_value("voice", "am_adam")
    config.set_value("muted", "true")
    values, error = config.load()
    assert error is None
    assert values["speed"] == 1.25
    assert values["voice"] == "am_adam"
    assert values["muted"] is True
    assert values["sentences"] == 3


def test_set_speed_out_of_range_is_refused_and_file_unchanged():
    config.set_value("speed", "1.5")
    before = config.config_path().read_text()
    with pytest.raises(config.ConfigError):
        config.set_value("speed", "9")
    assert config.config_path().read_text() == before


def test_unknown_key_is_refused():
    with pytest.raises(config.ConfigError):
        config.set_value("volume", "11")


def test_bad_band_mode_is_refused():
    with pytest.raises(config.ConfigError):
        config.set_value("band", "sometimes")


def test_mute_here_matches_subdirs_and_symlinks(tmp_path):
    project = tmp_path / "proj"
    (project / "sub").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(project)
    config.mute(project / "")
    values, _ = config.load()
    assert config.is_muted(values, str(project / "sub"))
    assert config.is_muted(values, str(link))
    assert not config.is_muted(values, str(tmp_path))
    config.unmute(link)
    values, _ = config.load()
    assert not config.is_muted(values, str(project))


def test_global_mute_and_unmute():
    config.mute(None)
    assert config.is_muted(config.load()[0], "/anywhere")
    config.unmute(None)
    assert not config.is_muted(config.load()[0], "/anywhere")


def test_strings_with_quotes_round_trip():
    config.set_value("voice", 'a "quoted" \\ voice')
    assert config.load()[0]["voice"] == 'a "quoted" \\ voice'


def test_wrong_typed_values_in_the_file_fall_back_to_defaults():
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text('sentences = true\nspeed = 2\nmuted = "yes"\n')
    values, error = config.load()
    assert error is None
    assert values["sentences"] == 3
    assert values["speed"] == 2.0
    assert values["muted"] is False
