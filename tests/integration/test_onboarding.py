def test_registration_success_message(client):
    response = client.get("/auth")
    assert 'id="dm-auth-success"' in response.text


def test_registration_requires_sign_in(client):
    source = client.get("/js/account.js").text
    registration = source.split("await accountAPI.register(payload);", 1)[1]
    assert "await accountAPI.logout();" in registration
    assert "Please sign in to continue." in registration


def test_workspace_creation_closes_dialog(client):
    source = client.get("/js/workspace-account.js").text
    assert "await refreshWorkspaces(workspace.id);" in source
    assert "dialog.close();" in source


def test_workspace_enter_submission(client):
    source = client.get("/js/workspace-account.js").text
    assert 'event.key === "Enter"' in source
    assert ".requestSubmit()" in source
