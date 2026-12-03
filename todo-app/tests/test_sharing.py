"""Tests for view-only list sharing."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import event

from app.core.access import get_list_access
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

    def test_page_and_fragment(self, client, bob, shared):
        """Test the page and sidebar-click fragment show the todos read-only."""
        sign_in(client, bob)

        for response in (client.get(f"/app/lists/{shared.id}"), client.get(f"/api/lists/{shared.id}")):
            assert response.status_code == 200
            for text in (b"Buy milk", b"Semi-skimmed", b"Dec 24", b"High", b"Call mum"):
                assert text in response.content, text
            assert b"completed" in response.content
            assert b"disabled" in response.content
            self._assert_read_only(response.content)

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
        sign_in(client, bob)

        response = client.post("/api/lists/reorder", data={"list_id": [shared.id, b.id, a.id]})

        assert response.status_code == 200
        assert list_state(db_session, shared)[3] == 0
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
