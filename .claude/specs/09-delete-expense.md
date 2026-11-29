# Spec: Delete Expense

## Overview
Step 9 lets a logged-in user permanently remove one of their own expenses via
`/expenses/<id>/delete`. Deletion is destructive and irreversible, so the GET
handler does NOT delete immediately — it renders a lightweight confirmation
page showing the expense that will be removed (date, category, description,
amount). The POST handler performs the actual delete, scoped to both `id` and
`user_id` for ownership safety, then redirects to `/profile` with a flash
message. A new `delete_expense` query helper is added to `database/queries.py`.
The transactions table in `profile.html` gains a "Delete" link per row (next
to the existing Edit link). The existing `GET /expenses/<id>/delete` placeholder
route in `app.py` (which currently returns a string) is replaced.

## Depends on
- Step 1: Database setup (`expenses` table exists with `id`, `user_id`,
  `category`, `amount`, `date`, `description`)
- Step 3: Login / Logout (`session["user_id"]` is set and enforced)
- Step 5: Profile page renders transactions (the delete link lives there)
- Step 8: Edit Expense (establishes the ownership-checked pattern and the
  `get_expense_by_id` helper this step reuses)

## Routes
- `GET /expenses/<int:id>/delete` — render a confirmation page for the expense
  — logged-in only
- `POST /expenses/<int:id>/delete` — delete the expense and redirect to
  `/profile` — logged-in only

## Database changes
No new tables or columns. All required columns already exist in `expenses`:
`id`, `user_id`, `category`, `amount`, `date`, `description`.

## Templates
- **Create**: `templates/delete_expense.html`
  - Extends `base.html`
  - Title block: "Delete Expense — Spendly"
  - A confirmation card showing the expense details:
    - Date (`expense.date`)
    - Category (with the same `cat-badge--{{ category | lower }}` badge used
      on the profile page for visual consistency)
    - Description (`expense.description` or `"—"` if `None`)
    - Amount as `₹{{ "%.2f"|format(expense.amount) }}` (INR — never £ or $)
  - A `<form method="POST">` containing:
    - A red/danger "Delete expense" submit button
    - A "Cancel" link pointing back to `/profile` (must NOT submit the form)
  - A warning sentence making it clear this action cannot be undone
  - Reuse existing CSS classes (`expense-page`, `expense-inner`, `expense-card`,
    `btn-primary`, etc.) from `add_expense.css` — no new CSS file needed
    unless a danger-button style is genuinely missing; if so, add a
    `.btn-danger` class using CSS variables only (no hardcoded hex)

- **Modify**: `templates/profile.html`
  - In the "Actions" cell of each transaction row, add a "Delete" link next
    to the existing "Edit" link:
    `<a href="{{ url_for('delete_expense', id=tx.id) }}">Delete</a>`
  - Use `url_for()` — never hardcode `/expenses/.../delete`

## Files to change
- `database/queries.py`
  - Add `delete_expense(expense_id, user_id)` — issues a parameterised
    `DELETE FROM expenses WHERE id = ? AND user_id = ?` and returns the
    number of rows deleted (always 0 or 1)
- `app.py`
  - Import `delete_expense` from `database.queries` (note: `get_expense_by_id`
    is already imported for the edit route — reuse it)
  - Replace the GET-only placeholder at `/expenses/<int:id>/delete` with a
    full GET + POST handler:
    - Apply `@login_required` (the placeholder currently has none)
    - Change the decorator to:
      `@app.route("/expenses/<int:id>/delete", methods=["GET", "POST"])`
    - GET: call `get_expense_by_id(id, g.user["id"])`; `abort(404)` if not
      found or not owned; render `delete_expense.html` with `expense`
    - POST: call `delete_expense(id, g.user["id"])`; if 0 rows affected,
      `abort(404)`; otherwise flash "Expense deleted successfully!" and
      redirect to `url_for("profile")`
  - Remove the old `return "Delete expense — coming in Step 9"` line

- `templates/profile.html`
  - Add the Delete link in the Actions cell, next to Edit

## Files to create
- `templates/delete_expense.html` — the delete-confirmation template

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` only via `get_db()`
- Parameterised queries only — never string-format values into SQL
- Foreign keys PRAGMA must be enabled on every connection (already done in `get_db()`)
- `delete_expense` must include `user_id = ?` in its `WHERE` clause as an
  ownership guard — never allow deleting another user's expense
- Unauthenticated access to GET or POST must redirect to `/login` (via
  `@login_required`)
- If the expense does not exist or belongs to another user, return a 404 on
  both GET and POST
- GET must NOT delete anything — it only renders the confirmation page
- After a successful POST delete, redirect to `url_for("profile")` with a
  flash message — do NOT render the form again
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles
- Currency must always display as ₹ — never £ or $
- All internal links must use `url_for()` — never hardcode URLs

## Definition of done
- [ ] Visiting `/expenses/<id>/delete` while logged out redirects to `/login`
- [ ] Visiting `/expenses/<id>/delete` for a non-existent or other user's
  expense returns 404
- [ ] Visiting `/expenses/<id>/delete` while logged in shows a confirmation
  page with the expense's date, category, description and amount
- [ ] The confirmation page has a "Delete expense" submit button and a
  "Cancel" link back to `/profile`
- [ ] The confirmation page contains a warning that the action cannot be undone
- [ ] Submitting the confirmation form (POST) redirects to `/profile` and the
  expense no longer appears in the transaction list
- [ ] After deletion the summary stats (total spent, transaction count) on
  `/profile` reflect the removal
- [ ] Attempting to delete the same expense twice returns 404 on the second
  attempt
- [ ] Each row in the profile transaction table has a "Delete" link pointing
  to the correct URL alongside the existing "Edit" link