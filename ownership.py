"""Per-user data ownership.

Every private table inherits ``Owned``. Routes filter by owner explicitly with
``owned()`` and ``find()``. A session-level guard applies the same rule to ORM
statements as a second line of defence, and fails closed when no user is set.
The user id only ever comes from the verified session, never from request data.
"""
from contextlib import contextmanager

from flask import g, has_app_context
from sqlalchemy import Column, ForeignKey, Integer, Table, event, inspect
from sqlalchemy.orm import declared_attr, with_loader_criteria
from sqlalchemy.sql import visitors


class OwnershipError(RuntimeError):
    """A private record was accessed without the right owner."""


class Owned:
    # Nullable only so rows created before accounts existed can be kept until
    # they are claimed. Unowned rows are invisible to every user.
    @declared_attr
    def user_id(cls):
        return Column(Integer, ForeignKey("users.id"), index=True)


def current_user_id():
    user_id = g.get("user_id") if has_app_context() else None
    if user_id is None:
        raise OwnershipError("Private records need an authenticated user.")
    return user_id


@contextmanager
def acting_as(user_id):
    """Run trusted server code, such as the scheduler, for one user."""
    previous = g.get("user_id")
    g.user_id = user_id
    g.pop("record_cache", None)
    try:
        yield
    finally:
        g.user_id = previous
        g.pop("record_cache", None)


def owned(model):
    return model.query.filter(model.user_id == current_user_id())


def find(model, ident, lock=False):
    """Return the current user's row, or None. Other users' ids look missing."""
    query = owned(model).filter(model.id == ident)
    return (query.with_for_update() if lock else query).first()


def touches_private(statement):
    """Look through subqueries too, so that count() and similar are covered."""
    private = {model.__table__.name for model in Owned.__subclasses__()}
    return any(isinstance(element, Table) and element.name in private
               for element in visitors.iterate(statement))


def install_guard(session_factory):
    @event.listens_for(session_factory, "do_orm_execute")
    def scope_statement(state):
        if state.is_column_load or state.is_relationship_load:
            return
        if not (state.is_select or state.is_update or state.is_delete):
            return
        if not touches_private(state.statement):
            return
        user_id = current_user_id()
        state.statement = state.statement.options(
            with_loader_criteria(Owned, lambda cls: cls.user_id == user_id, include_aliases=True))

    @event.listens_for(session_factory, "before_flush")
    def enforce_owner(session, context, instances):
        for row in session.new:
            if isinstance(row, Owned):
                row.user_id = current_user_id()
        touched = [row for row in session.dirty if session.is_modified(row)] + list(session.deleted)
        for row in touched:
            if isinstance(row, Owned):
                if inspect(row).attrs.user_id.history.added or row.user_id != current_user_id():
                    raise OwnershipError("A record cannot be changed by another user.")
