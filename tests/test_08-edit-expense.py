"""Spec-based pytest tests for the Edit Expense feature (Step 8).

Spec: .claude/specs/08-edit-expense.md

The feature lets a logged-in user edit an existing expense via a pre-populated
form at /expenses/<id>/edit. GET loads the existing expense and renders the
form with current values; POST validates the submission and updates the row
in place. Ownership is enforced (user can only edit their own expenses).

Tests use a throwaway user whose rows are removed in teardown (FK cascade),
so they never disturb the shared seeded ``demo@spendly.com`` data that other
test modules (e.g. the Step 6 date-filter suite) depend on.
"""

import sys
import uuid
from pathlib import Path

import pytest

# Ensure the project root (which contains app.py) is on sys.path so that
# ``from app import app`` works when pytest is invoked from any cwd.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import app  # noqa: E402
from database.db import create_user, get_db  # noqa: E402
from database.queries import get_expense_by_id, update_expense  # noqa: E402

# The 7 fixed categories as defined in the spec / app.py
EXPENSE_CATEGORIES = [
    "Food", "Transport", "Bills", "Health",
    "Entertainment", "Shopping", "Other",
]


# ------------------------------------------------------------------ #
# Fixtures / helpers
# ------------------------------------------------------------------ #

@pytest.fixture
def isolated_user():
    """Create a throwaway user; delete it (and its expenses) on teardown.

    Returns the new user's id. Deleting the user relies on the
    ``ON DELETE CASCADE`` foreign key to remove any expenses it owns.
    """
    email = f"edit-expense-test-{uuid.uuid4().hex}@example.com"
    with app.app_context():
        user_id = create_user("Edit Expense Tester", email, "testpass123")
    yield user_id
    with app.app_context():
        db = get_db()
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        db.commit()


@pytest.fixture
def another_user():
    """Create a second throwaway user for ownership tests."""
    email = f"other-user-{uuid.uuid4().hex}@example.com"
    with app.app_context():
        user_id = create_user("Other User", email, "testpass123")
    yield user_id
    with app.app_context():
        db = get_db()
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        db.commit()


@pytest.fixture
def client():
    """A Flask test client with no logged-in session."""
    return app.test_client()


@pytest.fixture
def logged_in_client(client, isolated_user):
    """A Flask test client logged in as the throwaway user."""
    with client.session_transaction() as session:
        session["user_id"] = isolated_user
    return client


@pytest.fixture
def other_logged_in_client(client, another_user):
    """A Flask test client logged in as the *other* user."""
    with client.session_transaction() as session:
        session["user_id"] = another_user
    return client


def _html(response):
    """Return response body as text for HTML assertions."""
    return response.get_data(as_text=True)


def _count_expenses(user_id):
    """Count expense rows owned by ``user_id``."""
    with app.app_context():
        return get_db().execute(
            "SELECT COUNT(*) FROM expenses WHERE user_id = ?", (user_id,)
        ).fetchone()[0]


def _fetch_expense(user_id, expense_id):
    """Fetch a specific expense row by id for the given user."""
    with app.app_context():
        return get_db().execute(
            "SELECT * FROM expenses WHERE user_id = ? AND id = ?",
            (user_id, expense_id),
        ).fetchone()


def _insert_test_expense(user_id, amount=50.0, category="Food", date="2026-03-20", description="Test expense"):
    """Insert a test expense and return its id."""
    with app.app_context():
        cursor = get_db().execute(
            """
            INSERT INTO expenses (user_id, amount, category, date, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, amount, category, date, description),
        )
        get_db().commit()
        return cursor.lastrowid


# ------------------------------------------------------------------ #
# Unit tests: get_expense_by_id
# ------------------------------------------------------------------ #

def test_get_expense_by_id_valid_expense_and_user_returns_row(isolated_user):
    """Valid expense_id + correct user_id must return the matching row as a dict-like object."""
    expense_id = _insert_test_expense(isolated_user, 75.0, "Transport", "2026-03-21", "Bus fare")

    with app.app_context():
        row = get_expense_by_id(expense_id, isolated_user)

    assert row is not None, "expected a row for owned expense"
    assert row["id"] == expense_id
    assert row["user_id"] == isolated_user
    assert row["amount"] == pytest.approx(75.0)
    assert row["category"] == "Transport"
    assert row["date"] == "2026-03-21"
    assert row["description"] == "Bus fare"


def test_get_expense_by_id_valid_expense_wrong_user_returns_none(isolated_user, another_user):
    """Valid expense_id + wrong user_id must return None (ownership enforced)."""
    expense_id = _insert_test_expense(isolated_user, 75.0, "Transport", "2026-03-21", "Bus fare")

    with app.app_context():
        row = get_expense_by_id(expense_id, another_user)

    assert row is None, "expected None for another user's expense"


def test_get_expense_by_id_nonexistent_expense_returns_none(isolated_user):
    """Non-existent expense_id must return None."""
    with app.app_context():
        row = get_expense_by_id(999999, isolated_user)

    assert row is None, "expected None for non-existent expense"


# ------------------------------------------------------------------ #
# Unit tests: update_expense
# ------------------------------------------------------------------ #

def test_update_expense_valid_user_updates_row(isolated_user):
    """Valid expense_id + correct user_id + new amount must update the row in DB."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Original")

    with app.app_context():
        rows_updated = update_expense(expense_id, isolated_user, 99.0, "Health", "2026-03-22", "Updated")

    assert rows_updated == 1, "expected exactly one row updated"

    row = _fetch_expense(isolated_user, expense_id)
    assert row is not None
    assert row["amount"] == pytest.approx(99.0)
    assert row["category"] == "Health"
    assert row["date"] == "2026-03-22"
    assert row["description"] == "Updated"


def test_update_expense_wrong_user_leaves_row_unchanged(isolated_user, another_user):
    """Valid expense_id + wrong user_id must leave row unchanged (0 rows affected, no error)."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Original")

    with app.app_context():
        rows_updated = update_expense(expense_id, another_user, 99.0, "Health", "2026-03-22", "Updated")

    assert rows_updated == 0, "expected zero rows updated for another user's expense"

    row = _fetch_expense(isolated_user, expense_id)
    assert row is not None
    assert row["amount"] == pytest.approx(50.0)
    assert row["category"] == "Food"
    assert row["date"] == "2026-03-20"
    assert row["description"] == "Original"


# ------------------------------------------------------------------ #
# Auth guard: GET /expenses/<id>/edit
# ------------------------------------------------------------------ #

def test_edit_expense_get_unauthenticated_redirects_to_login(client, isolated_user):
    """Unauthenticated GET /expenses/<id>/edit must redirect (302) to /login."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Test")

    response = client.get(f"/expenses/{expense_id}/edit")

    assert response.status_code == 302
    location = response.headers["Location"]
    assert "/login" in location, f"expected redirect to /login, got {location!r}"


def test_edit_expense_get_authenticated_own_expense_returns_200_with_prefilled_form(logged_in_client, isolated_user):
    """Authenticated GET /expenses/<id>/edit for own expense returns 200 with form pre-filled."""
    expense_id = _insert_test_expense(isolated_user, 123.45, "Bills", "2026-04-15", "Electricity bill")

    response = logged_in_client.get(f"/expenses/{expense_id}/edit")

    assert response.status_code == 200
    html = _html(response)

    # Form elements present
    assert "<form" in html
    assert 'method="POST"' in html
    assert f'action="/expenses/{expense_id}/edit"' in html

    # Amount pre-filled
    assert 'name="amount"' in html
    assert 'value="123.45"' in html or 'value="123.45"' in html

    # Category dropdown has correct option pre-selected
    assert 'name="category"' in html
    assert 'selected' in html
    assert '>Bills<' in html or '>Bills</option>' in html

    # Date pre-filled
    assert 'name="date"' in html
    assert 'value="2026-04-15"' in html

    # Description pre-filled
    assert 'name="description"' in html
    assert 'value="Electricity bill"' in html

    # Submit button says "Save Changes"
    assert "Save Changes" in html

    # Cancel link back to profile
    assert 'href="/profile"' in html or 'href="/profile"' in html


def test_edit_expense_get_authenticated_other_user_returns_404(other_logged_in_client, isolated_user):
    """Authenticated GET for another user's expense must return 404."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Test")

    response = other_logged_in_client.get(f"/expenses/{expense_id}/edit")

    assert response.status_code == 404


def test_edit_expense_get_authenticated_nonexistent_id_returns_404(logged_in_client):
    """Authenticated GET for non-existent expense_id must return 404."""
    response = logged_in_client.get("/expenses/999999/edit")

    assert response.status_code == 404


# ------------------------------------------------------------------ #
# Auth guard: POST /expenses/<id>/edit
# ------------------------------------------------------------------ #

def test_edit_expense_post_unauthenticated_redirects_to_login(client, isolated_user):
    """Unauthenticated POST /expenses/<id>/edit must redirect (302) to /login."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Test")

    response = client.post(
        f"/expenses/{expense_id}/edit",
        data={
            "amount": "75.0",
            "category": "Food",
            "date": "2026-03-21",
            "description": "Sneaky",
        },
    )

    assert response.status_code == 302
    location = response.headers["Location"]
    assert "/login" in location, f"expected redirect to /login, got {location!r}"
    assert _count_expenses(isolated_user) == 1, "row count must not change when logged out"


# ------------------------------------------------------------------ #
# POST /expenses/<id>/edit: valid data
# ------------------------------------------------------------------ #

def test_edit_expense_post_valid_data_redirects_and_updates(logged_in_client, isolated_user):
    """Valid POST redirects to /profile (302) and updates the row in the database."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Original")

    response = logged_in_client.post(
        f"/expenses/{expense_id}/edit",
        data={
            "amount": "99.0",
            "category": "Health",
            "date": "2026-03-22",
            "description": "Updated",
        },
    )

    assert response.status_code == 302
    location = response.headers["Location"]
    assert "/profile" in location, f"expected redirect to /profile, got {location!r}"

    row = _fetch_expense(isolated_user, expense_id)
    assert row is not None
    assert row["amount"] == pytest.approx(99.0)
    assert row["category"] == "Health"
    assert row["date"] == "2026-03-22"
    assert row["description"] == "Updated"


def test_edit_expense_post_authenticated_other_user_returns_404(other_logged_in_client, isolated_user):
    """Authenticated POST for another user's expense must return 404."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Test")

    response = other_logged_in_client.post(
        f"/expenses/{expense_id}/edit",
        data={
            "amount": "75.0",
            "category": "Food",
            "date": "2026-03-21",
            "description": "Hack attempt",
        },
    )

    assert response.status_code == 404

    # Original row must be unchanged
    row = _fetch_expense(isolated_user, expense_id)
    assert row["amount"] == pytest.approx(50.0)
    assert row["category"] == "Food"
    assert row["description"] == "Test"


# ------------------------------------------------------------------ #
# POST /expenses/<id>/edit: validation errors
# ------------------------------------------------------------------ #

@pytest.mark.parametrize(
    "amount",
    ["", "0", "-5", "abc", "  "],
    ids=["missing", "zero", "negative", "non-numeric", "whitespace"],
)
def test_edit_expense_post_invalid_amount_rerenders_with_error(
    logged_in_client, isolated_user, amount,
):
    """A missing / zero / negative / non-numeric amount re-renders with error and submitted values retained."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Original")

    response = logged_in_client.post(
        f"/expenses/{expense_id}/edit",
        data={
            "amount": amount,
            "category": "Food",
            "date": "2026-03-21",
            "description": "Test",
        },
    )

    assert response.status_code == 200, "invalid amount must re-render the form"
    html = _html(response)
    assert 'class="form-error"' in html, "expected an error message to be shown"

    # Submitted values (not original) must be retained in the form (stripped).
    # Whitespace-only input strips to an empty string, which renders as value="".
    if str(amount).strip():
        assert f'value="{amount.strip()}"' in html, f"submitted amount {amount!r} should be retained"

    # Row in DB must be unchanged
    row = _fetch_expense(isolated_user, expense_id)
    assert row["amount"] == pytest.approx(50.0)


def test_edit_expense_post_invalid_category_rerenders_with_error(
    logged_in_client, isolated_user,
):
    """A category outside the fixed list re-renders with an error message."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Original")

    response = logged_in_client.post(
        f"/expenses/{expense_id}/edit",
        data={
            "amount": "50.0",
            "category": "InvalidCategory",
            "date": "2026-03-21",
            "description": "Test",
        },
    )

    assert response.status_code == 200
    html = _html(response)
    assert 'class="form-error"' in html, "expected an error message to be shown"

    # Submitted values retained (amount and date; invalid category cannot be
    # retained in the <select> of valid options, which is correct behavior).
    assert 'value="50.0"' in html
    assert 'value="2026-03-21"' in html

    # Row in DB must be unchanged
    row = _fetch_expense(isolated_user, expense_id)
    assert row["category"] == "Food"


@pytest.mark.parametrize(
    "bad_date",
    ["not-a-date", "2026-13-01", "20-03-2026", ""],
    ids=["garbage", "bad-month", "wrong-format", "missing"],
)
def test_edit_expense_post_invalid_date_rerenders_with_error(
    logged_in_client, isolated_user, bad_date,
):
    """A malformed / missing date re-renders the form with an error message."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Original")

    response = logged_in_client.post(
        f"/expenses/{expense_id}/edit",
        data={
            "amount": "50.0",
            "category": "Food",
            "date": bad_date,
            "description": "Test",
        },
    )

    assert response.status_code == 200
    html = _html(response)
    assert 'class="form-error"' in html, "expected an error message to be shown"

    # Submitted values retained
    assert 'value="50.0"' in html
    if bad_date:
        assert f'value="{bad_date}"' in html

    # Row in DB must be unchanged
    row = _fetch_expense(isolated_user, expense_id)
    assert row["date"] == "2026-03-20"


# ------------------------------------------------------------------ #
# POST /expenses/<id>/edit: no description (optional field)
# ------------------------------------------------------------------ #

@pytest.mark.parametrize(
    "description",
    ["", "   "],
    ids=["empty", "whitespace-only"],
)
def test_edit_expense_post_no_description_saves_null(
    logged_in_client, isolated_user, description,
):
    """Omitting the description is valid; the row updates with description as NULL."""
    expense_id = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Original description")

    response = logged_in_client.post(
        f"/expenses/{expense_id}/edit",
        data={
            "amount": "25.0",
            "category": "Health",
            "date": "2026-03-21",
            "description": description,
        },
    )

    assert response.status_code == 302, "no error expected when description is blank"
    location = response.headers["Location"]
    assert "/profile" in location, f"expected redirect to /profile, got {location!r}"

    row = _fetch_expense(isolated_user, expense_id)
    assert row is not None
    assert row["description"] is None, "blank description must be stored as NULL"
    assert row["amount"] == pytest.approx(25.0)
    assert row["category"] == "Health"
    assert row["date"] == "2026-03-21"


# ------------------------------------------------------------------ #
# Profile page: Edit link presence
# ------------------------------------------------------------------ #

def test_profile_page_includes_edit_links_for_each_transaction(logged_in_client, isolated_user):
    """Each row in the profile transaction table must have an Edit link pointing to the correct URL."""
    expense_id_1 = _insert_test_expense(isolated_user, 50.0, "Food", "2026-03-20", "Lunch")
    expense_id_2 = _insert_test_expense(isolated_user, 75.0, "Transport", "2026-03-21", "Bus")

    response = logged_in_client.get("/profile")
    assert response.status_code == 200
    html = _html(response)

    # Check both edit links are present with correct URLs
    assert f'href="/expenses/{expense_id_1}/edit"' in html
    assert f'href="/expenses/{expense_id_2}/edit"' in html

    # "Actions" column header present
    assert "<th>Actions</th>" in html

    # "Edit" text present in each action cell
    edit_count = html.count(">Edit<")
    assert edit_count >= 2, f"expected at least 2 'Edit' links, found {edit_count}"