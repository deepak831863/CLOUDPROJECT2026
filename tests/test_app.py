from contextlib import contextmanager

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

import app as application


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, parameters=()):
        self.connection.last_query = query
        self.connection.queries.append((query, parameters))
        if "FROM admins WHERE username" in query:
            self.result = self.connection.admin
        elif "FROM admins WHERE id" in query:
            self.result = self.connection.admin
        elif "SELECT COUNT(*) AS total FROM admins" in query:
            self.result = {"total": 0}
        elif "COUNT(*) AS total" in query or "COUNT(DISTINCT course)" in query:
            self.result = {"total": 0}
        elif "SELECT * FROM students WHERE id" in query:
            self.result = self.connection.student
        else:
            self.result = None

    def fetchone(self):
        return self.result

    def fetchall(self):
        if "FROM admins ORDER BY id" in self.connection.last_query:
            return self.connection.admins
        return []


class FakeConnection:
    def __init__(self, admin=None, student=None):
        self.admin = admin
        self.student = student
        self.queries = []
        self.admins = []
        self.last_query = ""

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def client(monkeypatch):
    test_app = application.create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SECRET_KEY": "test-key-not-used-outside-tests",
            "APP_ENV": "testing",
        }
    )
    connection = FakeConnection(
        admin={
            "id": 1,
            "username": "admin",
            "password_hash": generate_password_hash("correct horse battery staple"),
            "is_superadmin": True,
        }
    )

    @contextmanager
    def fake_get_db(_app):
        yield connection

    monkeypatch.setattr(application, "get_db", fake_get_db)
    test_app.config["FAKE_CONNECTION"] = connection
    return test_app.test_client(), test_app


def test_health_endpoint_does_not_require_a_database(client):
    test_client, _app = client
    response = test_client.get("/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_private_pages_redirect_to_login(client):
    test_client, _app = client
    response = test_client.get("/students")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login?next=%2Fstudents")


def test_add_student_page_renders_for_an_administrator(client):
    test_client, _app = client
    with test_client.session_transaction() as browser_session:
        browser_session["_user_id"] = "1"
        browser_session["_fresh"] = True

    response = test_client.get("/students/add")

    assert response.status_code == 200
    assert b"Add a student" in response.data


def test_dashboard_renders_empty_state_and_statistics(client):
    test_client, _app = client
    with test_client.session_transaction() as browser_session:
        browser_session["_user_id"] = "1"
        browser_session["_fresh"] = True

    response = test_client.get("/")

    assert response.status_code == 200
    assert b"Total students" in response.data
    assert b"Your student list starts here" in response.data


def test_admin_login_uses_password_hash(client):
    test_client, _app = client
    response = test_client.post(
        "/login",
        data={"username": "admin", "password": "correct horse battery staple"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")


def test_bad_password_does_not_create_a_session(client):
    test_client, _app = client
    response = test_client.post(
        "/login", data={"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 200
    assert b"username or password was not correct" in response.data


def test_only_primary_admin_can_open_account_management(client):
    test_client, test_app = client
    test_app.config["FAKE_CONNECTION"].admin["is_superadmin"] = False
    with test_client.session_transaction() as browser_session:
        browser_session["_user_id"] = "1"
        browser_session["_fresh"] = True

    response = test_client.get("/admin-accounts")

    assert response.status_code == 403


def test_primary_admin_can_create_a_regular_admin_account(client):
    test_client, test_app = client
    with test_client.session_transaction() as browser_session:
        browser_session["_user_id"] = "1"
        browser_session["_fresh"] = True

    page = test_client.get("/admin-accounts")
    assert page.status_code == 200
    assert b"Create account" in page.data

    response = test_client.post(
        "/admin-accounts",
        data={
            "username": "faculty-admin",
            "password": "a-strong-password-123",
            "confirm_password": "a-strong-password-123",
        },
    )

    assert response.status_code == 302
    insert_query, parameters = next(
        (query, parameters)
        for query, parameters in test_app.config["FAKE_CONNECTION"].queries
        if "INSERT INTO admins" in query
    )
    assert "is_superadmin" in insert_query
    assert parameters[0] == "faculty-admin"
    assert check_password_hash(parameters[1], "a-strong-password-123")
    assert parameters[2] is False


def test_initial_admin_command_generates_one_time_password(client):
    _test_client, test_app = client
    result = test_app.test_cli_runner().invoke(
        args=["init-admin", "--username", "admin"]
    )

    assert result.exit_code == 0
    assert "Username: admin" in result.output
    assert "Generated password (shown once):" in result.output
    insert_query, parameters = next(
        (query, parameters)
        for query, parameters in test_app.config["FAKE_CONNECTION"].queries
        if "INSERT INTO admins" in query
    )
    assert "is_superadmin" in insert_query
    assert parameters[0] == "admin"
    assert check_password_hash(
        parameters[1],
        result.output.split("Generated password (shown once): ")[1].splitlines()[0],
    )
    assert parameters[2] is True


def test_student_search_keeps_search_text_in_sql_parameters(client):
    test_client, test_app = client
    with test_client.session_transaction() as browser_session:
        browser_session["_user_id"] = "1"
        browser_session["_fresh"] = True

    connection = test_app.config["FAKE_CONNECTION"]
    response = test_client.get("/students?q=Riya%25")

    assert response.status_code == 200
    search_query = next(
        (query, parameters)
        for query, parameters in connection.queries
        if "WHERE full_name LIKE %s OR roll_number LIKE %s" in query
    )
    assert search_query[1] == ("%Riya%%", "%Riya%%")
