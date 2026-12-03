"""Todo list routes."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import EmailStr
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.access import get_list_access, record_first_open
from app.core.deps import get_current_user_id
from app.database import ListShare, Todo, TodoList, User, get_db, utc_now
from app.utils import format_date, format_date_input, is_due_today, is_overdue

router = APIRouter(prefix="/api/lists", tags=["lists"])
templates = Jinja2Templates(directory="src/app/templates")

# Add utility functions to template globals
templates.env.globals["is_overdue"] = is_overdue
templates.env.globals["is_due_today"] = is_due_today
templates.env.globals["format_date"] = format_date
templates.env.globals["format_date_input"] = format_date_input

# Same rule as the TodoListCreate/TodoListUpdate schemas in app.models.todo_list
COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


@router.get("", response_class=HTMLResponse)
async def get_lists(
    request: Request,
    user_id: Annotated[str, Depends(get_current_user_id)],
    db: Session = Depends(get_db),
):
    """Get all lists for sidebar."""
    lists = (
        db.query(TodoList)
        .filter(TodoList.user_id == user_id)
        .order_by(TodoList.position)
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="partials/sidebar_lists.html",
        context={"lists": lists, "active_list": None},
    )


@router.post("", response_class=HTMLResponse)
async def create_list(
    request: Request,
    user_id: Annotated[str, Depends(get_current_user_id)],
    name: Annotated[str, Form()],
    description: Annotated[str | None, Form()] = None,
    color: Annotated[str, Form()] = "#3b82f6",
    db: Session = Depends(get_db),
):
    """Create a new todo list."""
    # Validate name
    if not name.strip():
        return templates.TemplateResponse(
            request=request,
            name="partials/error.html",
            context={"error": "Name is required"},
        )

    if len(name) > 100:
        return templates.TemplateResponse(
            request=request,
            name="partials/error.html",
            context={"error": "Name must be 100 characters or less"},
        )

    if not COLOR_PATTERN.fullmatch(color):
        return templates.TemplateResponse(
            request=request,
            name="partials/error.html",
            context={"error": "Invalid color"},
        )

    # Calculate next position
    max_pos = (
        db.query(func.max(TodoList.position))
        .filter(TodoList.user_id == user_id)
        .scalar()
    )
    new_pos = (max_pos or -1) + 1

    # Create list
    new_list = TodoList(
        user_id=user_id,
        name=name.strip(),
        description=description.strip() if description else None,
        color=color,
        position=new_pos,
    )
    db.add(new_list)
    db.commit()
    db.refresh(new_list)

    # Return list item for sidebar and redirect to the new list
    response = templates.TemplateResponse(
        request=request,
        name="partials/todo_list_item.html",
        context={"list": new_list, "active_list": None},
    )
    response.headers["HX-Redirect"] = f"/app/lists/{new_list.id}"
    return response


def _error(request: Request, message: str, status_code: int = 200):
    """Render the error partial."""
    return templates.TemplateResponse(
        request=request,
        name="partials/error.html",
        context={"error": message},
        status_code=status_code,
    )


@router.get("/{list_id}", response_class=HTMLResponse)
async def get_list(
    request: Request,
    list_id: str,
    user_id: Annotated[str, Depends(get_current_user_id)],
    db: Session = Depends(get_db),
):
    """Get a specific list and its todos, for its owner or a recipient."""
    access = get_list_access(db, list_id, user_id)
    if not access:
        return _error(request, "List not found", 404)
    if access.role == "recipient":
        record_first_open(db, access.share)

    todos = (
        db.query(Todo)
        .filter(Todo.list_id == list_id)
        .order_by(Todo.position)
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="partials/todo_list_content.html",
        context={"list": access.list, "todos": todos, "role": access.role},
    )


def _resolve_recipient(db: Session, email: str) -> User | None:
    """Find the user an owner means by a trimmed email, matching case-insensitively.

    When several accounts differ only by case, only an exact match is accepted.
    """
    matches = db.query(User).filter(func.lower(User.email) == func.lower(email)).all()
    if len(matches) > 1:
        matches = [user for user in matches if user.email == email]
    return matches[0] if len(matches) == 1 else None


def _active_shares(db: Session, list_id: str) -> list[ListShare]:
    """Get a list's active shares, oldest first."""
    return (
        db.query(ListShare)
        .filter(ListShare.list_id == list_id, ListShare.ended_at.is_(None))
        .order_by(ListShare.created_at)
        .all()
    )


def _recipients(request: Request, db: Session, list_obj: TodoList):
    """Render the Share dialog's list of current recipients."""
    return templates.TemplateResponse(
        request=request,
        name="partials/share_recipients.html",
        context={"list": list_obj, "shares": _active_shares(db, list_obj.id)},
    )


@router.post("/{list_id}/shares", response_class=HTMLResponse)
async def share_list(
    request: Request,
    list_id: str,
    user_id: Annotated[str, Depends(get_current_user_id)],
    email: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
):
    """Share a list view-only with an existing user, found by email."""
    access = get_list_access(db, list_id, user_id)
    if not access:
        return _error(request, "List not found", 404)
    if access.role != "owner":
        return _error(request, "Not authorized", 403)

    email = email.strip()
    if not email:
        return _error(request, "Email is required")
    try:
        EmailStr._validate(email)  # validation only; match on the trimmed input
    except Exception:
        return _error(request, "Invalid email format")

    recipient = _resolve_recipient(db, email)
    if not recipient:
        return _error(request, "No user with that email")
    if recipient.id == user_id:
        return _error(request, "You can't share a list with yourself")
    if any(share.recipient_id == recipient.id for share in _active_shares(db, list_id)):
        return _error(request, "This list is already shared with that user")

    db.add(ListShare(list_id=list_id, recipient_id=recipient.id))
    db.commit()

    return _recipients(request, db, access.list)


@router.get("/{list_id}/shares", response_class=HTMLResponse)
async def get_shares(
    request: Request,
    list_id: str,
    user_id: Annotated[str, Depends(get_current_user_id)],
    db: Session = Depends(get_db),
):
    """List a list's current recipients, for its owner."""
    access = get_list_access(db, list_id, user_id)
    if not access:
        return _error(request, "List not found", 404)
    if access.role != "owner":
        return _error(request, "Not authorized", 403)

    return _recipients(request, db, access.list)


@router.delete("/{list_id}/shares/{share_id}", response_class=HTMLResponse)
async def revoke_share(
    request: Request,
    list_id: str,
    share_id: str,
    user_id: Annotated[str, Depends(get_current_user_id)],
    db: Session = Depends(get_db),
):
    """End one active share of the owner's list; the row stays for measurement."""
    access = get_list_access(db, list_id, user_id)
    if not access:
        return _error(request, "List not found", 404)
    if access.role != "owner":
        return _error(request, "Not authorized", 403)

    share = (
        db.query(ListShare)
        .filter(
            ListShare.id == share_id,
            ListShare.list_id == list_id,
            ListShare.ended_at.is_(None),
        )
        .first()
    )
    if not share:
        return _error(request, "Share not found", 404)

    # End, never delete: removing it from list.shares would hard-delete it (ADR-003)
    share.ended_at = utc_now()
    db.commit()

    return _recipients(request, db, access.list)


@router.post("/{list_id}/leave", response_class=HTMLResponse)
async def leave_list(
    request: Request,
    list_id: str,
    user_id: Annotated[str, Depends(get_current_user_id)],
    db: Session = Depends(get_db),
):
    """End the caller's own share of a list and go back to their own lists."""
    access = get_list_access(db, list_id, user_id)
    if not access:
        return _error(request, "List not found", 404)
    if access.role != "recipient":
        return _error(request, "Not authorized", 403)

    # End, never delete: removing it from list.shares would hard-delete it (ADR-003)
    access.share.ended_at = utc_now()
    db.commit()

    response = Response(status_code=200)
    response.headers["HX-Redirect"] = "/app"
    return response


@router.put("/{list_id}", response_class=HTMLResponse)
async def update_list(
    request: Request,
    list_id: str,
    user_id: Annotated[str, Depends(get_current_user_id)],
    name: Annotated[str, Form()],
    description: Annotated[str | None, Form()] = None,
    color: Annotated[str, Form()] = "#3b82f6",
    db: Session = Depends(get_db),
):
    """Update a todo list."""
    access = get_list_access(db, list_id, user_id)
    if not access:
        return _error(request, "List not found", 404)
    if access.role != "owner":
        return _error(request, "Not authorized", 403)
    list_obj = access.list

    # Validate name
    if not name.strip():
        return templates.TemplateResponse(
            request=request,
            name="partials/error.html",
            context={"error": "Name is required"},
        )

    if len(name) > 100:
        return templates.TemplateResponse(
            request=request,
            name="partials/error.html",
            context={"error": "Name must be 100 characters or less"},
        )

    if not COLOR_PATTERN.fullmatch(color):
        return templates.TemplateResponse(
            request=request,
            name="partials/error.html",
            context={"error": "Invalid color"},
        )

    list_obj.name = name.strip()
    list_obj.description = description.strip() if description else None
    list_obj.color = color
    db.commit()
    db.refresh(list_obj)

    return templates.TemplateResponse(
        request=request,
        name="partials/todo_list_item.html",
        context={"list": list_obj, "active_list": list_obj},
    )


@router.delete("/{list_id}")
async def delete_list(
    request: Request,
    list_id: str,
    user_id: Annotated[str, Depends(get_current_user_id)],
    db: Session = Depends(get_db),
):
    """Delete a todo list (CASCADE deletes todos)."""
    access = get_list_access(db, list_id, user_id)
    if not access:
        return Response(status_code=404)
    if access.role != "owner":
        return Response(status_code=403)

    db.delete(access.list)
    db.commit()

    response = Response(status_code=200)
    response.headers["HX-Redirect"] = "/app"
    return response


@router.post("/reorder", response_class=HTMLResponse)
async def reorder_lists(
    request: Request,
    user_id: Annotated[str, Depends(get_current_user_id)],
    list_id: Annotated[list[str], Form()],
    db: Session = Depends(get_db),
):
    """Reorder lists based on drag-and-drop. list_id contains IDs in new order."""
    # Update positions based on order received
    for position, lid in enumerate(list_id):
        list_obj = db.query(TodoList).filter(
            TodoList.id == lid, TodoList.user_id == user_id
        ).first()
        if list_obj:
            list_obj.position = position

    db.commit()

    # Return updated sidebar lists
    lists = (
        db.query(TodoList)
        .filter(TodoList.user_id == user_id)
        .order_by(TodoList.position)
        .all()
    )

    # Determine active list from referer URL
    referer = request.headers.get("referer", "")
    active_list_id = None
    if "/app/lists/" in referer:
        active_list_id = referer.split("/app/lists/")[-1].split("?")[0]

    active_list = None
    if active_list_id:
        active_list = db.query(TodoList).filter(TodoList.id == active_list_id).first()

    return templates.TemplateResponse(
        request=request,
        name="partials/sidebar_lists.html",
        context={"lists": lists, "active_list": active_list},
    )
