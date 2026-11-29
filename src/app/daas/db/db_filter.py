"""Typed row filters for the repositories (instead of SQL text built from strings).

    Eq(Colnames.Owner, 5)                       owner = 5
    Or(Eq(Colnames.Owner, 5), Eq(Colnames.Owner, 0))
    And(Eq(Colnames.Name, "x"), Eq(Colnames.ObjectId, "o"))

Values are always bound parameters. They are converted to the type of the column,
so a number that arrives as a string still matches an integer column.
"""

from dataclasses import dataclass
from typing import Any, Type

from sqlalchemy import and_, false, or_
from sqlalchemy.sql.elements import ColumnElement

from app.daas.db.db_model import Colnames


class Filter:
    """Base of all filters: turns itself into a SQL expression for a mapped class"""

    def clause(self, mapping: Type) -> ColumnElement[bool]:
        raise NotImplementedError()


@dataclass(frozen=True)
class Eq(Filter):
    """column equals value"""

    column: Colnames
    value: Any

    def clause(self, mapping: Type) -> ColumnElement[bool]:
        col = getattr(mapping, self.column.value)
        try:
            wanted = col.type.python_type
        except NotImplementedError:
            wanted = str
        if wanted is int:
            try:
                return col == int(self.value)
            except (TypeError, ValueError):
                return false()
        return col == str(self.value)


@dataclass(frozen=True)
class Or(Filter):
    """either side matches"""

    left: Filter
    right: Filter

    def clause(self, mapping: Type) -> ColumnElement[bool]:
        return or_(self.left.clause(mapping), self.right.clause(mapping))


@dataclass(frozen=True)
class And(Filter):
    """both sides match"""

    left: Filter
    right: Filter

    def clause(self, mapping: Type) -> ColumnElement[bool]:
        return and_(self.left.clause(mapping), self.right.clause(mapping))
