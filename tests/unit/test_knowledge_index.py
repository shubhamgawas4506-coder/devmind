from backend.services.knowledge_service import fingerprint


def test_fingerprint_deterministic():
    files = [("main.py", "a" * 64)]
    assert fingerprint(files) == fingerprint(files)


def test_fingerprint_order_independent():
    files = [
        ("main.py", "a" * 64),
        ("helper.py", "b" * 64),
    ]

    assert fingerprint(files) == fingerprint(list(reversed(files)))


def test_fingerprint_content_change():
    assert fingerprint([("main.py", "a" * 64)]) != fingerprint([("main.py", "b" * 64)])


def test_fingerprint_path_change():
    assert fingerprint([("main.py", "a" * 64)]) != fingerprint([("other.py", "a" * 64)])


def test_fingerprint_deleted_file():
    assert fingerprint([("main.py", "a" * 64)]) != fingerprint([])
