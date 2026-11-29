from backend.core.config import settings


def test_application_name():
    assert settings.app_name == "DevMind"


def test_application_version():
    assert settings.app_version == "1.0.0"


def test_secret_key_exists():
    assert len(settings.secret_key.get_secret_value()) >= 32


def test_secret_key_representation_is_masked():
    secret = settings.secret_key.get_secret_value()
    assert secret not in repr(settings)


def test_frontend_directory_exists():
    assert settings.frontend_dir.is_dir()
