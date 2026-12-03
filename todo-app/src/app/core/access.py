"""Single-list access: who may see a list, as its owner or through an active share."""

from typing import NamedTuple, Optional

from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.database import ListShare, Todo, TodoList, User, utc_now


class ListAccess(NamedTuple):
    list: TodoList
    role: str  # "owner" or "recipient"
    share: Optional[ListShare]  # the active share; None for the owner


def get_list_access(db: Session, list_id: str, user_id: str) -> Optional[ListAccess]:
    """Return the list with the caller's role, or None when the caller has no access."""
    list_obj = db.query(TodoList).filter(TodoList.id == list_id).first()
    if not list_obj:
        return None
    if list_obj.user_id == user_id:
        return ListAccess(list_obj, "owner", None)

    share = (
        db.query(ListShare)
        .filter(
            ListShare.list_id == list_id,
            ListShare.recipient_id == user_id,
            ListShare.ended_at.is_(None),
        )
        .first()
    )
    if not share:
        return None
    return ListAccess(list_obj, "recipient", share)


def record_first_open(db: Session, share: ListShare) -> None:
    """Record now as a share's first open, unless an open is already recorded."""
    # One conditional update, so a repeated or concurrent open never moves the time;
    # commit only when it set one, since a commit expires everything the route loaded
    updated = db.query(ListShare).filter(
        ListShare.id == share.id, ListShare.first_opened_at.is_(None)
    ).update({ListShare.first_opened_at: utc_now()}, synchronize_session=False)
    if updated:
        db.commit()


def get_shared_with_me(db: Session, user_id: str) -> list:
    """Return the lists actively shared with a user, in one query, oldest share first.

    Each row carries the list's id, name and color, its owner's email and its
    number of incomplete todos.
    """
    return (
        db.query(
            TodoList.id.label("id"),
            TodoList.name.label("name"),
            TodoList.color.label("color"),
            User.email.label("owner_email"),
            func.count(Todo.id).label("count"),
        )
        .select_from(ListShare)
        .join(TodoList, ListShare.list_id == TodoList.id)
        .join(User, TodoList.user_id == User.id)
        .outerjoin(Todo, and_(Todo.list_id == TodoList.id, Todo.is_completed.is_(False)))
        .filter(ListShare.recipient_id == user_id, ListShare.ended_at.is_(None))
        .group_by(ListShare.id, TodoList.id, TodoList.name, TodoList.color, User.email)
        .order_by(ListShare.created_at)
        .all()
    )
