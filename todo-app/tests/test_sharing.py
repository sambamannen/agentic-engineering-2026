"""Tests for view-only list sharing."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import event

from app.core.access import get_list_access, record_first_open
from app.core.deps import create_session
from app.database import ListShare, Todo, TodoList, User


# Helpers shared by the sharing stories


def make_user(db_session, email: str) -> User:
    """Create and return a registered user."""
    user = User(email=email, password="password")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def sign_in(client, user: User) -> None:
    """Make the client act as the given user."""
    client.cookies.set("session_id", create_session(user.id))


def make_list(db_session, owner: User, name: str, position: int = 0) -> TodoList:
    """Create and return a list owned by the given user."""
    todo_list = TodoList(user_id=owner.id, name=name, position=position)
    db_session.add(todo_list)
    db_session.commit()
    db_session.refresh(todo_list)
    return todo_list


def make_todo(db_session, todo_list: TodoList, title: str, **fields) -> Todo:
    """Create and return a todo in the given list."""
    fields.setdefault("priority", "low")
    todo = Todo(list_id=todo_list.id, title=title, **fields)
    db_session.add(todo)
    db_session.commit()
    db_session.refresh(todo)
    return todo


def make_share(db_session, todo_list: TodoList, recipient: User, ended: bool = False) -> ListShare:
    """Share a list with a user; an ended share is already revoked or left."""
    share = ListShare(
        list_id=todo_list.id,
        recipient_id=recipient.id,
        ended_at=datetime.now(timezone.utc) if ended else None,
    )
    db_session.add(share)
    db_session.commit()
    db_session.refresh(share)
    return share


def share_count(db_session) -> int:
    """Count every share row."""
    return db_session.query(ListShare).count()


OWNER_CONTROLS = (
    b"edit-todo-btn",
    b"delete-todo-btn",
    b"todo-drag-handle",
    b"/toggle",
)

CHANGE_CONTROLS = (
    b'hx-post="/api/todos"',
    b"hx-patch",
    b"edit-todo-btn",
    b"delete-todo-btn",
    b"todo-drag-handle",
    b"edit-list-header-btn",
    b"delete-list-header-btn",
    b"share-list-header-btn",
)


@pytest.fixture
def owner(db_session):
    return make_user(db_session, "owner@example.com")


@pytest.fixture
def bob(db_session):
    return make_user(db_session, "bob@example.com")


@pytest.fixture
def groceries(db_session, owner):
    return make_list(db_session, owner, "Groceries")


class TestShareStorage:
    """Test share rows and their cascades."""

    def test_deleting_shared_list_removes_its_shares(self, client, db_session, owner, bob, groceries):
        """Test deleting a shared list through the route removes its shares."""
        make_share(db_session, groceries, bob)
        sign_in(client, owner)

        response = client.delete(f"/api/lists/{groceries.id}")

        assert response.status_code == 200
        assert share_count(db_session) == 0

    def test_deleting_owner_removes_shares_of_their_lists(self, db_session, owner, bob, groceries):
        """Test deleting an owner removes the shares of their lists and keeps others."""
        other_owner = make_user(db_session, "other@example.com")
        other_list = make_list(db_session, other_owner, "Other")
        make_share(db_session, groceries, bob)
        kept = make_share(db_session, other_list, bob)

        db_session.delete(owner)
        db_session.commit()

        assert [s.id for s in db_session.query(ListShare).all()] == [kept.id]

    def test_deleting_recipient_removes_their_shares(self, db_session, owner, bob, groceries):
        """Test deleting a recipient removes the shares they received and keeps others."""
        carol = make_user(db_session, "carol@example.com")
        make_share(db_session, groceries, bob)
        kept = make_share(db_session, groceries, carol)

        db_session.delete(bob)
        db_session.commit()

        assert [s.id for s in db_session.query(ListShare).all()] == [kept.id]


class TestListAccess:
    """Test the single-list access helper."""

    def test_owner(self, db_session, owner, groceries):
        """Test the owner gets the list with role owner and no share."""
        access = get_list_access(db_session, groceries.id, owner.id)
        assert access == (groceries, "owner", None)

    def test_active_recipient(self, db_session, groceries, bob):
        """Test an active recipient gets the list, role recipient and the share."""
        share = make_share(db_session, groceries, bob)
        access = get_list_access(db_session, groceries.id, bob.id)
        assert access == (groceries, "recipient", share)

    def test_no_access(self, db_session, groceries, bob):
        """Test an ended share, a stranger and an unknown id get nothing."""
        dave = make_user(db_session, "dave@example.com")
        make_share(db_session, groceries, dave, ended=True)

        assert get_list_access(db_session, groceries.id, dave.id) is None
        assert get_list_access(db_session, groceries.id, bob.id) is None
        assert get_list_access(db_session, "no-such-list", bob.id) is None


class TestShareList:
    """Test sharing a list by email."""

    def _share(self, client, todo_list, email):
        return client.post(f"/api/lists/{todo_list.id}/shares", data={"email": email})

    def test_trimmed_case_insensitive_match(self, client, db_session, owner, bob, groceries):
        """Test the email is trimmed and matched without regard to case."""
        sign_in(client, owner)

        response = self._share(client, groceries, " Bob@Example.com ")

        assert response.status_code == 200
        assert b"bob@example.com" in response.content
        share = db_session.query(ListShare).one()
        assert (share.list_id, share.recipient_id) == (groceries.id, bob.id)

    def test_case_only_duplicates_need_exact_match(self, client, db_session, owner, groceries):
        """Test accounts differing only by case are never guessed between."""
        upper = make_user(db_session, "Bob@x.com")
        lower = make_user(db_session, "bob@x.com")
        sign_in(client, owner)

        ambiguous = self._share(client, groceries, "BOB@x.com")
        assert b"No user with that email" in ambiguous.content
        assert share_count(db_session) == 0

        exact = self._share(client, groceries, "bob@x.com")
        assert exact.status_code == 200
        assert [s.recipient_id for s in db_session.query(ListShare).all()] == [lower.id]
        assert upper.id != lower.id

    @pytest.mark.parametrize(
        "email, message",
        [
            ("nobody@example.com", b"No user with that email"),
            ("owner@example.com", b"You can&#39;t share a list with yourself"),
            ("bob@example.com", b"This list is already shared with that user"),
            ("", b"Email is required"),
            ("   ", b"Email is required"),
            ("not-an-email", b"Invalid email format"),
        ],
    )
    def test_unshareable_email(self, client, db_session, owner, bob, groceries, email, message):
        """Test unshareable emails get a message and change nothing."""
        make_share(db_session, groceries, bob)
        sign_in(client, owner)

        response = self._share(client, groceries, email)

        assert response.status_code == 200
        assert message in response.content
        assert share_count(db_session) == 1

    def test_reshare_after_ended_share(self, client, db_session, owner, groceries):
        """Test sharing again after a share ended creates a new active share."""
        dave = make_user(db_session, "dave@example.com")
        ended = make_share(db_session, groceries, dave, ended=True)
        sign_in(client, owner)

        response = self._share(client, groceries, "dave@example.com")

        assert response.status_code == 200
        assert response.content.count(b"dave@example.com") == 1
        new = db_session.query(ListShare).filter(ListShare.id != ended.id).one()
        assert new.recipient_id == dave.id
        assert new.ended_at is None and new.first_opened_at is None

    def test_recipient_list_leaves_out_ended_shares(self, client, db_session, owner, bob, groceries):
        """Test the response's recipient list shows active shares only."""
        dave = make_user(db_session, "dave@example.com")
        make_share(db_session, groceries, dave, ended=True)
        sign_in(client, owner)

        response = self._share(client, groceries, "bob@example.com")

        assert b"bob@example.com" in response.content
        assert b"dave@example.com" not in response.content

    def test_only_owner_can_share(self, client, db_session, owner, bob, groceries):
        """Test a recipient is refused with 403 and a stranger gets 404."""
        carol = make_user(db_session, "carol@example.com")
        make_user(db_session, "third@example.com")
        make_share(db_session, groceries, bob)

        sign_in(client, bob)
        as_recipient = self._share(client, groceries, "third@example.com")
        assert as_recipient.status_code == 403
        assert b"Not authorized" in as_recipient.content

        sign_in(client, carol)
        as_stranger = self._share(client, groceries, "third@example.com")
        unknown = client.post("/api/lists/no-such-list/shares", data={"email": "third@example.com"})
        assert as_stranger.status_code == unknown.status_code == 404
        assert b"List not found" in as_stranger.content

        assert share_count(db_session) == 1


class TestShareDialog:
    """Test the Share action is offered to the owner only."""

    def test_owner_sees_share_action(self, client, db_session, owner, groceries):
        """Test the owner's page and fragment carry the Share button and the page the dialog."""
        sign_in(client, owner)

        page = client.get(f"/app/lists/{groceries.id}")
        fragment = client.get(f"/api/lists/{groceries.id}")

        assert b"share-list-header-btn" in page.content
        assert b"share-list-header-btn" in fragment.content
        assert f'data-list-id="{groceries.id}"'.encode() in fragment.content
        assert b'id="share-list-form"' in page.content
        assert b'name="email"' in page.content

    def test_recipient_has_no_share_action(self, client, db_session, groceries, bob):
        """Test the recipient's page and fragment carry no Share button."""
        make_share(db_session, groceries, bob)
        sign_in(client, bob)

        page = client.get(f"/app/lists/{groceries.id}")
        fragment = client.get(f"/api/lists/{groceries.id}")

        assert b"share-list-header-btn" not in page.content
        assert b"share-list-header-btn" not in fragment.content


class TestSharedWithMe:
    """Test the recipient's "Shared with me" sidebar section."""

    def test_section_lists_active_shares_apart_from_own_lists(self, client, db_session, bob):
        """Test shared lists appear in their own section with owner and count, in share order."""
        own = make_list(db_session, bob, "Groceries")
        alice = make_user(db_session, "alice@example.com")
        zed = make_user(db_session, "zed@example.com")
        first = make_list(db_session, zed, "Trip")
        second = make_list(db_session, alice, "Groceries")
        for title in ("a", "b", "c"):
            make_todo(db_session, second, title)
        make_todo(db_session, second, "done", is_completed=True)
        ended = make_list(db_session, alice, "Old plans")
        make_share(db_session, first, bob)
        make_share(db_session, second, bob)
        make_share(db_session, ended, bob, ended=True)
        sign_in(client, bob)

        html = client.get(f"/app/lists/{own.id}").text
        my_lists, shared = html.split('id="shared-lists"')

        assert "Shared with me" in shared
        assert f'id="list-{own.id}"' in my_lists and f'id="list-{own.id}"' not in shared
        assert shared.index(f'id="list-{first.id}"') < shared.index(f'id="list-{second.id}"')
        entry = shared.split(f'id="list-{second.id}"')[1].split("</div>\n    </div>")[0]
        assert "Groceries" in entry and "alice@example.com" in entry
        assert '<span class="list-count">3</span>' in entry
        empty_entry = shared.split(f'id="list-{first.id}"')[1].split(f'id="list-{second.id}"')[0]
        assert "Trip" in empty_entry
        assert '<span class="list-count">0</span>' in empty_entry
        assert "zed@example.com" in shared
        assert "Old plans" not in html

    def test_no_section_without_shares(self, client, db_session, bob):
        """Test a user with nothing shared sees no "Shared with me" section."""
        own = make_list(db_session, bob, "Mine")
        sign_in(client, bob)

        html = client.get(f"/app/lists/{own.id}").text

        assert "Shared with me" not in html

    def test_deleted_list_leaves_the_section(self, client, db_session, owner, bob, groceries):
        """Test a deleted shared list has no entry on the recipient's next page load."""
        make_share(db_session, groceries, bob)
        sign_in(client, owner)
        client.delete(f"/api/lists/{groceries.id}")

        sign_in(client, bob)
        html = client.get("/app").text

        assert f"list-{groceries.id}" not in html
        assert "Shared with me" not in html

    def test_section_costs_one_query(self, client, db_session):
        """Test the section loads in one statement however many lists are shared."""
        engine = db_session.get_bind()

        def statements_for_app(shared_count: int) -> list[str]:
            recipient = make_user(db_session, f"recipient{shared_count}@example.com")
            for i in range(shared_count):
                owner = make_user(db_session, f"owner{shared_count}-{i}@example.com")
                todo_list = make_list(db_session, owner, f"List {i}")
                make_todo(db_session, todo_list, "open")
                make_share(db_session, todo_list, recipient)
            sign_in(client, recipient)
            seen: list[str] = []

            def record(conn, cursor, statement, *args):
                seen.append(statement)

            event.listen(engine, "before_cursor_execute", record)
            try:
                response = client.get("/app")
            finally:
                event.remove(engine, "before_cursor_execute", record)
            assert response.status_code == 200
            assert response.text.count("shared-list-item") == shared_count
            return seen

        one = statements_for_app(1)
        three = statements_for_app(3)

        assert len(one) == len(three)
        reading_shares = [s for s in three if "list_shares" in s]
        assert len(reading_shares) == 1
        assert [s for s in three if "todos" in s] == reading_shares


class TestRecipientReadOnly:
    """Test a recipient reads a shared list without any change control."""

    @pytest.fixture
    def shared(self, db_session, owner, bob, groceries):
        make_list(db_session, bob, "Bob's own")
        make_todo(
            db_session,
            groceries,
            "Buy milk",
            note="Semi-skimmed",
            due_date=datetime(2026, 12, 24),
            priority="high",
        )
        make_todo(db_session, groceries, "Call mum", is_completed=True)
        make_share(db_session, groceries, bob)
        return groceries

    def _assert_read_only(self, content: bytes) -> None:
        for control in CHANGE_CONTROLS:
            assert control not in content, control

    def test_page_and_fragment(self, client, db_session, bob, shared):
        """Test the page and sidebar-click fragment show the todos read-only."""
        done = db_session.query(Todo).filter(Todo.title == "Call mum").one()
        open_todo = db_session.query(Todo).filter(Todo.title == "Buy milk").one()
        sign_in(client, bob)

        for response in (client.get(f"/app/lists/{shared.id}"), client.get(f"/api/lists/{shared.id}")):
            assert response.status_code == 200
            for text in (b"Buy milk", b"Semi-skimmed", b"Dec 24", b"High", b"Call mum"):
                assert text in response.content, text
            assert b"completed" in response.content
            assert b"disabled" in response.content
            self._assert_read_only(response.content)
            checkboxes = {
                todo.id: response.content.split(f'id="todo-{todo.id}"'.encode())[1].split(b"</sl-checkbox>")[0]
                for todo in (done, open_todo)
            }
            assert b"checked" in checkboxes[done.id] and b"disabled" in checkboxes[done.id]
            assert b"disabled" in checkboxes[open_todo.id]
            assert b"checked" not in checkboxes[open_todo.id]

    def test_todo(self, client, db_session, bob, shared):
        """Test a recipient gets a single todo read-only."""
        todo = db_session.query(Todo).filter(Todo.title == "Buy milk").one()
        sign_in(client, bob)

        response = client.get(f"/api/todos/{todo.id}")

        assert response.status_code == 200
        assert b"Buy milk" in response.content
        self._assert_read_only(response.content)

    def test_search(self, client, db_session, bob, shared):
        """Test a recipient's search returns only the shared list's matches."""
        mine = db_session.query(TodoList).filter(TodoList.name == "Bob's own").one()
        make_todo(db_session, mine, "Buy milk too")
        sign_in(client, bob)

        response = client.get("/api/todos/search", params={"list_id": shared.id, "q": "buy"})

        assert response.status_code == 200
        assert b"Buy milk" in response.content
        assert b"Buy milk too" not in response.content
        assert b"Call mum" not in response.content
        self._assert_read_only(response.content)

    def test_no_active_share_gets_todays_response(self, client, db_session, shared):
        """Test a stranger and an ended share get today's responses for another user's list."""
        todo = db_session.query(Todo).filter(Todo.title == "Buy milk").one()
        carol = make_user(db_session, "carol@example.com")
        dave = make_user(db_session, "dave@example.com")
        make_share(db_session, shared, dave, ended=True)

        for user in (carol, dave):
            sign_in(client, user)
            page = client.get(f"/app/lists/{shared.id}", follow_redirects=False)
            fragment = client.get(f"/api/lists/{shared.id}")
            search = client.get("/api/todos/search", params={"list_id": shared.id, "q": ""})
            single = client.get(f"/api/todos/{todo.id}")

            assert page.status_code == 302 and page.headers["location"] == "/app"
            assert fragment.status_code == 404 and b"List not found" in fragment.content
            assert search.status_code == 404 and b"List not found" in search.content
            assert single.status_code == 403


class TestOwnerControls:
    """Test the owner's views and fragments keep every control."""

    def test_owner_views_keep_controls(self, client, db_session, owner, groceries):
        """Test every owner response rendering list content or a todo carries its controls."""
        todo = make_todo(db_session, groceries, "Milk")
        sign_in(client, owner)

        responses = {
            "page": client.get(f"/app/lists/{groceries.id}"),
            "fragment": client.get(f"/api/lists/{groceries.id}"),
            "create": client.post("/api/todos", data={"list_id": groceries.id, "title": "Eggs"}),
            "update": client.put(f"/api/todos/{todo.id}", data={"title": "Oat milk"}),
            "toggle": client.patch(f"/api/todos/{todo.id}/toggle"),
            "get": client.get(f"/api/todos/{todo.id}"),
            "search": client.get("/api/todos/search", params={"list_id": groceries.id, "q": ""}),
        }

        for name, response in responses.items():
            assert response.status_code == 200, name
            for control in OWNER_CONTROLS:
                assert control in response.content, (name, control)
        for name in ("page", "fragment"):
            for control in (b'hx-post="/api/todos"', b"edit-list-header-btn", b"delete-list-header-btn"):
                assert control in responses[name].content, (name, control)


class TestShareJourney:
    """Test the share-and-view flow end to end."""

    def test_owner_shares_recipient_reads_read_only(self, client, db_session, owner, bob, groceries):
        """Test an owner shares a list and the recipient reads it read-only."""
        make_todo(db_session, groceries, "Milk")
        make_todo(db_session, groceries, "Bread", is_completed=True)

        sign_in(client, owner)
        shared = client.post(f"/api/lists/{groceries.id}/shares", data={"email": "bob@example.com"})
        assert shared.status_code == 200
        assert b"bob@example.com" in shared.content

        sign_in(client, bob)
        app_page = client.get("/app")
        assert app_page.status_code == 200
        sidebar = app_page.text.split('id="shared-lists"')[1]
        assert "Groceries" in sidebar and "owner@example.com" in sidebar
        assert '<span class="list-count">1</span>' in sidebar
        assert f'hx-get="/api/lists/{groceries.id}"' in sidebar

        opened = client.get(f"/api/lists/{groceries.id}")
        assert opened.status_code == 200
        assert b"Milk" in opened.content and b"Bread" in opened.content
        assert b"completed" in opened.content
        for control in CHANGE_CONTROLS:
            assert control not in opened.content, control


def list_state(db_session, todo_list: TodoList) -> tuple | None:
    """Snapshot a list's editable fields, or None when it is gone."""
    db_session.expire_all()
    row = db_session.get(TodoList, todo_list.id)
    return (row.name, row.description, row.color, row.position) if row else None


def todos_state(db_session, todo_list: TodoList) -> list[tuple]:
    """Snapshot every todo in a list: title, completion and position."""
    db_session.expire_all()
    todos = (
        db_session.query(Todo)
        .filter(Todo.list_id == todo_list.id)
        .order_by(Todo.title)
        .all()
    )
    return [(t.title, t.is_completed, t.position) for t in todos]


class TestRecipientLockout:
    """Test a recipient cannot change a shared list or its todos through any route."""

    @pytest.fixture
    def shared(self, db_session, owner, bob):
        groceries = TodoList(
            user_id=owner.id,
            name="Groceries",
            description="Weekly",
            color="#3b82f6",
            position=0,
        )
        db_session.add(groceries)
        db_session.commit()
        make_todo(db_session, groceries, "Milk", position=0)
        make_todo(db_session, groceries, "Bread", position=1)
        make_share(db_session, groceries, bob)
        return groceries

    def test_list_update_and_delete(self, client, db_session, bob, shared):
        """Test a recipient's list update and delete are refused and the list is unchanged."""
        before = list_state(db_session, shared)
        sign_in(client, bob)

        update = client.put(
            f"/api/lists/{shared.id}",
            data={"name": "Mine", "description": "Taken", "color": "#ef4444"},
        )
        invalid_update = client.put(f"/api/lists/{shared.id}", data={"name": " "})
        delete = client.delete(f"/api/lists/{shared.id}")

        assert update.status_code == 403 and b"Not authorized" in update.content
        assert invalid_update.status_code == 403
        assert b"Not authorized" in invalid_update.content
        assert b"required" not in invalid_update.content
        assert delete.status_code == 403 and delete.content == b""
        assert list_state(db_session, shared) == before == ("Groceries", "Weekly", "#3b82f6", 0)

    @pytest.mark.parametrize("title", ["Eggs", ""])
    def test_todo_create(self, client, db_session, bob, shared, title):
        """Test a recipient's todo create is refused before its title is validated."""
        sign_in(client, bob)

        response = client.post("/api/todos", data={"list_id": shared.id, "title": title})

        assert response.status_code == 403
        assert b"Not authorized" in response.content
        assert b"Title is required" not in response.content
        assert len(todos_state(db_session, shared)) == 2

    def test_todo_changes(self, client, db_session, bob, shared):
        """Test a recipient's todo update, toggle, delete and reorder are refused."""
        milk = db_session.query(Todo).filter(Todo.title == "Milk").one()
        bread = db_session.query(Todo).filter(Todo.title == "Bread").one()
        before = todos_state(db_session, shared)
        sign_in(client, bob)

        update = client.put(f"/api/todos/{milk.id}", data={"title": "Oat milk"})
        invalid_update = client.put(f"/api/todos/{milk.id}", data={"title": ""})
        toggle = client.patch(f"/api/todos/{milk.id}/toggle")
        delete = client.delete(f"/api/todos/{bread.id}")
        reorder = client.post(f"/api/todos/{bread.id}/reorder", data={"position": 0})

        for response in (update, invalid_update, toggle):
            assert response.status_code == 403 and b"Not authorized" in response.content
        for response in (delete, reorder):
            assert response.status_code == 403 and response.content == b""
        assert todos_state(db_session, shared) == before == [
            ("Bread", False, 1),
            ("Milk", False, 0),
        ]

    def test_reorder_lists_skips_shared_list(self, client, db_session, bob, shared):
        """Test a recipient's list reorder skips the shared list and orders only their own."""
        a = make_list(db_session, bob, "A", position=0)
        b = make_list(db_session, bob, "B", position=1)
        shared.position = 3
        db_session.commit()
        sign_in(client, bob)

        response = client.post("/api/lists/reorder", data={"list_id": [shared.id, b.id, a.id]})

        assert response.status_code == 200
        assert list_state(db_session, shared)[3] == 3
        mine = db_session.query(TodoList).filter(TodoList.user_id == bob.id)
        assert [lst.name for lst in mine.order_by(TodoList.position)] == ["B", "A"]
        assert (b.position, a.position) == (1, 2)


class TestNoAccessResponses:
    """Test anyone without an active share gets today's response on every changing route."""

    @pytest.fixture
    def stranger(self, request, db_session, groceries):
        user = make_user(db_session, f"{request.param}@example.com")
        if request.param == "dave":
            make_share(db_session, groceries, user, ended=True)
        return user

    @pytest.mark.parametrize("stranger", ["carol", "dave"], indirect=True)
    def test_changing_routes(self, client, db_session, groceries, stranger):
        """Test a stranger or ended share gets a missing list's response, changing nothing."""
        milk = make_todo(db_session, groceries, "Milk", position=0)
        make_todo(db_session, groceries, "Bread", position=1)
        list_before = list_state(db_session, groceries)
        todos_before = todos_state(db_session, groceries)
        sign_in(client, stranger)

        update = client.put(f"/api/lists/{groceries.id}", data={"name": "Mine"})
        delete = client.delete(f"/api/lists/{groceries.id}")
        create = client.post("/api/todos", data={"list_id": groceries.id, "title": "Eggs"})
        todo_update = client.put(f"/api/todos/{milk.id}", data={"title": "Oat milk"})
        toggle = client.patch(f"/api/todos/{milk.id}/toggle")
        todo_delete = client.delete(f"/api/todos/{milk.id}")
        reorder = client.post(f"/api/todos/{milk.id}/reorder", data={"position": 1})

        for response in (update, create):
            assert response.status_code == 404 and b"List not found" in response.content
        assert delete.status_code == 404 and delete.content == b""
        for response in (todo_update, toggle):
            assert response.status_code == 403 and b"Not authorized" in response.content
        for response in (todo_delete, reorder):
            assert response.status_code == 403 and response.content == b""
        assert list_state(db_session, groceries) == list_before
        assert todos_state(db_session, groceries) == todos_before

    def test_unknown_list_id(self, authenticated_client):
        """Test a list id that does not exist gives the same list-level responses."""
        update = authenticated_client.put("/api/lists/no-such-list", data={"name": "Mine"})
        delete = authenticated_client.delete("/api/lists/no-such-list")
        create = authenticated_client.post(
            "/api/todos", data={"list_id": "no-such-list", "title": "Eggs"}
        )

        for response in (update, create):
            assert response.status_code == 404 and b"List not found" in response.content
        assert delete.status_code == 404 and delete.content == b""


# Revoke and leave


@pytest.fixture
def carol(db_session):
    return make_user(db_session, "carol@example.com")


def ended_times(db_session) -> dict:
    """Map every share id to its end time, read fresh from the database."""
    db_session.expire_all()
    return {share.id: share.ended_at for share in db_session.query(ListShare).all()}


def recipients(client, todo_list):
    """Ask for a list's recipients, as the Share dialog does when it opens."""
    return client.get(f"/api/lists/{todo_list.id}/shares")


def revoke(client, todo_list, share):
    """Revoke a share from a list's Share dialog."""
    return client.delete(f"/api/lists/{todo_list.id}/shares/{share.id}")


def leave(client, todo_list):
    """Leave a list shared with the signed-in user."""
    return client.post(f"/api/lists/{todo_list.id}/leave")


def shared_with_me_names(client) -> bytes:
    """Return the "Shared with me" section of the signed-in user's /app page."""
    page = client.get("/app").content
    start = page.find(b'id="shared-lists"')
    return page[start:] if start != -1 else b""


class TestRecipientList:
    """Test the Share dialog's list of current recipients."""

    def test_lists_active_recipients_only(self, client, db_session, owner, bob, carol, groceries):
        """Test the dialog lists active recipients with a Revoke action, not ended ones."""
        dave = make_user(db_session, "dave@example.com")
        bob_share = make_share(db_session, groceries, bob)
        carol_share = make_share(db_session, groceries, carol)
        make_share(db_session, groceries, dave, ended=True)
        sign_in(client, owner)

        response = recipients(client, groceries)

        assert response.status_code == 200
        assert b"bob@example.com" in response.content
        assert b"carol@example.com" in response.content
        assert b"dave@example.com" not in response.content
        assert response.content.index(b"bob@example.com") < response.content.index(b"carol@example.com")
        for share in (bob_share, carol_share):
            assert f'hx-delete="/api/lists/{groceries.id}/shares/{share.id}"'.encode() in response.content
        assert response.content.count(b"hx-delete") == 2

    def test_not_shared_with_anyone(self, client, db_session, owner):
        """Test a list without shares says it is not shared with anyone."""
        trip = make_list(db_session, owner, "Trip")
        sign_in(client, owner)

        response = recipients(client, trip)

        assert response.status_code == 200
        assert b"This list is not shared with anyone." in response.content

    def test_only_owner_sees_recipients(self, client, db_session, bob, carol, groceries):
        """Test a recipient gets 403 and a stranger the 404 a nonexistent list gets."""
        make_share(db_session, groceries, bob)
        eve = make_user(db_session, "eve@example.com")

        sign_in(client, bob)
        as_recipient = recipients(client, groceries)
        assert as_recipient.status_code == 403
        assert b"Not authorized" in as_recipient.content
        assert b"carol@example.com" not in as_recipient.content

        sign_in(client, eve)
        as_stranger = recipients(client, groceries)
        unknown = client.get("/api/lists/no-such-list/shares")
        assert as_stranger.status_code == unknown.status_code == 404
        assert b"List not found" in as_stranger.content
        assert b"List not found" in unknown.content


class TestRevoke:
    """Test the owner revoking a recipient."""

    def test_owner_revokes_recipient(self, client, db_session, owner, bob, carol, groceries):
        """Test revoking ends Bob's share, keeps Carol's and refuses Bob's open page."""
        bob_share = make_share(db_session, groceries, bob)
        carol_share = make_share(db_session, groceries, carol)
        sign_in(client, owner)

        response = revoke(client, groceries, bob_share)

        assert response.status_code == 200
        assert b"carol@example.com" in response.content
        assert b"bob@example.com" not in response.content
        ended = ended_times(db_session)
        assert ended[bob_share.id] is not None
        assert ended[carol_share.id] is None
        assert share_count(db_session) == 2

        sign_in(client, bob)
        assert b"Groceries" not in shared_with_me_names(client)
        page = client.get(f"/app/lists/{groceries.id}", follow_redirects=False)
        fragment = client.get(f"/api/lists/{groceries.id}")
        assert page.status_code == 302 and page.headers["location"] == "/app"
        assert fragment.status_code == 404 and b"List not found" in fragment.content

    def test_only_owner_revokes(self, client, db_session, owner, bob, carol, groceries):
        """Test recipient, stranger and mismatched revokes are refused and change nothing."""
        make_share(db_session, groceries, bob)
        carol_share = make_share(db_session, groceries, carol)
        dave = make_user(db_session, "dave@example.com")
        ended_share = make_share(db_session, groceries, dave, ended=True)
        eve = make_user(db_session, "eve@example.com")
        other = make_list(db_session, owner, "Trip", position=1)
        foreign_share = make_share(db_session, other, eve)
        before = ended_times(db_session)

        sign_in(client, bob)
        as_recipient = revoke(client, groceries, carol_share)
        assert as_recipient.status_code == 403
        assert b"Not authorized" in as_recipient.content

        sign_in(client, eve)
        as_stranger = revoke(client, groceries, carol_share)
        unknown = client.delete(f"/api/lists/no-such-list/shares/{carol_share.id}")
        assert as_stranger.status_code == unknown.status_code == 404
        assert b"List not found" in as_stranger.content

        sign_in(client, owner)
        for share in (ended_share, foreign_share):
            mismatched = revoke(client, groceries, share)
            assert mismatched.status_code == 404
            assert b"not found" in mismatched.content

        assert ended_times(db_session) == before


class TestLeave:
    """Test a recipient leaving a shared list."""

    def test_recipient_leaves(self, client, db_session, owner, bob, carol, groceries):
        """Test leaving ends only the leaver's share, redirects to /app and leaves the owner's dialog."""
        share = make_share(db_session, groceries, bob)
        carol_share = make_share(db_session, groceries, carol)
        sign_in(client, bob)

        response = leave(client, groceries)

        assert response.status_code == 200
        assert response.headers["HX-Redirect"] == "/app"
        ended = ended_times(db_session)
        assert ended[share.id] is not None
        assert ended[carol_share.id] is None
        assert share_count(db_session) == 2
        assert b"Groceries" not in shared_with_me_names(client)

        sign_in(client, owner)
        dialog = recipients(client, groceries).content
        assert b"bob@example.com" not in dialog
        assert b"carol@example.com" in dialog

    def test_nothing_to_leave(self, client, db_session, owner, groceries):
        """Test the owner gets 403, and a stranger and an ended share get 404."""
        eve = make_user(db_session, "eve@example.com")
        dave = make_user(db_session, "dave@example.com")
        make_share(db_session, groceries, dave, ended=True)
        before = ended_times(db_session)

        sign_in(client, owner)
        as_owner = leave(client, groceries)
        assert as_owner.status_code == 403
        assert b"Not authorized" in as_owner.content

        for user in (eve, dave):
            sign_in(client, user)
            response = leave(client, groceries)
            assert response.status_code == 404
            assert b"List not found" in response.content
            assert "HX-Redirect" not in response.headers

        assert ended_times(db_session) == before


class TestRevokeLeaveControls:
    """Test the Revoke and Leave controls are offered to the right user."""

    def test_owner_gets_share_and_no_leave(self, client, db_session, owner, bob, groceries):
        """Test the owner's page has Share but no Leave, and Share loads the recipients."""
        share = make_share(db_session, groceries, bob)
        sign_in(client, owner)

        page = client.get(f"/app/lists/{groceries.id}")
        fragment = client.get(f"/api/lists/{groceries.id}")
        dialog = recipients(client, groceries)
        script = client.get("/static/js/app.js")

        assert b"share-list-header-btn" in page.content
        for response in (page, fragment):
            assert b"leave-list-header-btn" not in response.content
        assert b"/api/lists/${id}/shares" in script.content
        assert b"htmx.ajax('GET'" in script.content
        assert f'hx-delete="/api/lists/{groceries.id}/shares/{share.id}"'.encode() in dialog.content
        assert dialog.content.count(b"revoke-share-btn") == 1
        assert dialog.content.count(b'hx-params="none"') == dialog.content.count(b"revoke-share-btn")

    def test_recipient_gets_leave_and_no_revoke(self, client, db_session, bob, groceries):
        """Test the recipient's page and fragment hold Leave and no Revoke control."""
        make_share(db_session, groceries, bob)
        sign_in(client, bob)

        page = client.get(f"/app/lists/{groceries.id}")
        fragment = client.get(f"/api/lists/{groceries.id}")
        script = client.get("/static/js/app.js")

        for response in (page, fragment):
            assert b"leave-list-header-btn" in response.content
            assert b"revoke-share-btn" not in response.content
            assert b"hx-delete" not in response.content
        assert b"/api/lists/${pendingDelete.id}/leave" in script.content


class TestReshare:
    """Test sharing again after a share was revoked or left."""

    def test_reshare_after_revoke_and_leave(self, client, db_session, owner, bob, carol, groceries):
        """Test re-sharing creates a new active share beside each ended one."""
        bob_share = make_share(db_session, groceries, bob)
        make_share(db_session, groceries, carol)

        sign_in(client, owner)
        assert revoke(client, groceries, bob_share).status_code == 200
        sign_in(client, carol)
        assert leave(client, groceries).status_code == 200

        sign_in(client, owner)
        for email in ("bob@example.com", "carol@example.com"):
            response = client.post(f"/api/lists/{groceries.id}/shares", data={"email": email})
            assert response.status_code == 200
            assert b"share-recipients" in response.content

        db_session.expire_all()
        for user in (bob, carol):
            rows = db_session.query(ListShare).filter(ListShare.recipient_id == user.id).all()
            assert len(rows) == 2
            assert sorted(row.ended_at is None for row in rows) == [False, True]
            active = next(row for row in rows if row.ended_at is None)
            assert active.first_opened_at is None

        dialog = recipients(client, groceries).content
        assert dialog.count(b"bob@example.com") == 1
        assert dialog.count(b"carol@example.com") == 1

        for user in (bob, carol):
            sign_in(client, user)
            assert b"Groceries" in shared_with_me_names(client)


# Record first open


def naive_utc_now() -> datetime:
    """Return now in UTC without a timezone, as SQLite hands back stored times."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def first_opened(db_session, share: ListShare):
    """Read a share's committed first-open time, dropping anything left uncommitted."""
    db_session.rollback()
    db_session.refresh(share)
    return share.first_opened_at


class TestFirstOpen:
    """Test a share records the first time its recipient opens the list."""

    def test_record_first_open_sets_once(self, db_session, groceries, bob):
        """Test recording sets an empty first open once, and the access helper never writes."""
        share = make_share(db_session, groceries, bob)
        get_list_access(db_session, groceries.id, bob.id)
        assert first_opened(db_session, share) is None

        record_first_open(db_session, share)
        recorded = first_opened(db_session, share)
        assert recorded is not None

        record_first_open(db_session, share)
        assert first_opened(db_session, share) == recorded

    def test_first_open_by_page(self, client, db_session, bob, groceries):
        """Test a recipient's first page load records a time within the request."""
        share = make_share(db_session, groceries, bob)
        sign_in(client, bob)

        start = naive_utc_now()
        response = client.get(f"/app/lists/{groceries.id}")
        end = naive_utc_now()

        assert response.status_code == 200
        assert b"Groceries" in response.content
        assert b"share-list-header-btn" not in response.content
        assert start <= first_opened(db_session, share) <= end

    def test_first_open_by_shared_with_me_click(self, client, db_session, bob, groceries):
        """Test a recipient's first fragment request records a time."""
        share = make_share(db_session, groceries, bob)
        sign_in(client, bob)

        start = naive_utc_now()
        response = client.get(f"/api/lists/{groceries.id}")
        end = naive_utc_now()

        assert response.status_code == 200
        assert b'id="list-content"' in response.content
        assert start <= first_opened(db_session, share) <= end

    def test_later_opens_keep_first_time(self, client, db_session, bob, groceries):
        """Test page and fragment opens leave an earlier first-open time unchanged."""
        share = make_share(db_session, groceries, bob)
        share.first_opened_at = datetime(2026, 1, 1, 9, 0)
        db_session.commit()
        sign_in(client, bob)

        page = client.get(f"/app/lists/{groceries.id}")
        fragment = client.get(f"/api/lists/{groceries.id}")

        assert page.status_code == fragment.status_code == 200
        assert first_opened(db_session, share) == datetime(2026, 1, 1, 9, 0)

    def test_app_search_and_todo_record_nothing(self, client, db_session, bob, groceries):
        """Test /app, search and a todo request leave the first open empty."""
        milk = make_todo(db_session, groceries, "Buy milk")
        share = make_share(db_session, groceries, bob)
        sign_in(client, bob)

        app_page = client.get("/app")
        search = client.get("/api/todos/search", params={"list_id": groceries.id, "q": "milk"})
        todo = client.get(f"/api/todos/{milk.id}")

        assert app_page.status_code == search.status_code == todo.status_code == 200
        assert b"Groceries" in app_page.content
        assert b"Buy milk" in search.content and b"Buy milk" in todo.content
        assert first_opened(db_session, share) is None

    def test_owner_opens_record_nothing(self, client, db_session, owner, bob, groceries):
        """Test the owner's page and fragment leave the recipient's first open empty."""
        share = make_share(db_session, groceries, bob)
        sign_in(client, owner)

        page = client.get(f"/app/lists/{groceries.id}")
        fragment = client.get(f"/api/lists/{groceries.id}")

        assert page.status_code == fragment.status_code == 200
        assert first_opened(db_session, share) is None

    def test_only_active_share_of_its_recipient_records(self, client, db_session, bob, carol, groceries):
        """Test Bob's open records on his share only, and Dave's ended share records nothing."""
        dave = make_user(db_session, "dave@example.com")
        bob_share = make_share(db_session, groceries, bob)
        carol_share = make_share(db_session, groceries, carol)
        dave_share = make_share(db_session, groceries, dave, ended=True)

        sign_in(client, bob)
        assert client.get(f"/app/lists/{groceries.id}").status_code == 200

        sign_in(client, dave)
        page = client.get(f"/app/lists/{groceries.id}", follow_redirects=False)
        fragment = client.get(f"/api/lists/{groceries.id}")
        assert page.status_code == 302 and page.headers["location"] == "/app"
        assert fragment.status_code == 404 and b"List not found" in fragment.content

        assert first_opened(db_session, bob_share) is not None
        assert first_opened(db_session, carol_share) is None
        assert first_opened(db_session, dave_share) is None

    def test_reshare_records_on_new_share(self, client, db_session, owner, bob, groceries):
        """Test an open after re-sharing records on the new share, not the ended one."""
        old = make_share(db_session, groceries, bob)
        sign_in(client, bob)
        assert client.get(f"/app/lists/{groceries.id}").status_code == 200
        old_time = first_opened(db_session, old)
        assert old_time is not None

        sign_in(client, owner)
        assert revoke(client, groceries, old).status_code == 200
        reshare = client.post(f"/api/lists/{groceries.id}/shares", data={"email": "bob@example.com"})
        assert reshare.status_code == 200
        db_session.expire_all()
        new = (
            db_session.query(ListShare)
            .filter(ListShare.recipient_id == bob.id, ListShare.ended_at.is_(None))
            .one()
        )
        assert new.first_opened_at is None

        sign_in(client, bob)
        assert client.get(f"/api/lists/{groceries.id}").status_code == 200

        assert first_opened(db_session, new) is not None
        assert first_opened(db_session, old) == old_time

    def test_reshare_unopened_records_on_new_share_only(self, client, db_session, owner, bob, groceries):
        """Test an open after re-sharing an unopened share leaves the ended share's first open empty."""
        old = make_share(db_session, groceries, bob)
        sign_in(client, owner)
        assert revoke(client, groceries, old).status_code == 200
        reshare = client.post(f"/api/lists/{groceries.id}/shares", data={"email": "bob@example.com"})
        assert reshare.status_code == 200
        db_session.expire_all()
        new = (
            db_session.query(ListShare)
            .filter(ListShare.recipient_id == bob.id, ListShare.ended_at.is_(None))
            .one()
        )

        sign_in(client, bob)
        assert client.get(f"/api/lists/{groceries.id}").status_code == 200

        assert first_opened(db_session, new) is not None
        assert first_opened(db_session, old) is None
