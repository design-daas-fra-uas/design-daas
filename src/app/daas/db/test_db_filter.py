"""The typed filters, run against a real (in-memory sqlite) database"""

import unittest

from sqlalchemy import Column, Integer, String, create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, declarative_base

from app.daas.db.db_filter import And, Eq, Or
from app.daas.db.db_model import Colnames

Base = declarative_base()


class Row(Base):
    __tablename__ = "rows"
    id = Column(String, primary_key=True)
    id_owner = Column(Integer)
    name = Column(String)
    id_object = Column(String)


class FilterTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.session = Session(engine)
        self.session.add_all(
            [
                Row(id="a", id_owner=5, name="x", id_object="o1"),
                Row(id="b", id_owner=0, name="y", id_object="o1"),
                Row(id="c", id_owner=7, name="x", id_object="o2"),
            ]
        )
        self.session.commit()

    def ids(self, flt):
        rows = self.session.query(Row).filter(flt.clause(Row)).all()
        return sorted(r.id for r in rows)

    def test_equal_on_text_and_on_a_number_given_as_text(self):
        self.assertEqual(self.ids(Eq(Colnames.Id, "a")), ["a"])
        self.assertEqual(self.ids(Eq(Colnames.Owner, 5)), ["a"])
        self.assertEqual(self.ids(Eq(Colnames.Owner, "5")), ["a"])

    def test_a_value_that_is_not_a_number_matches_nothing_for_a_number_column(self):
        self.assertEqual(self.ids(Eq(Colnames.Owner, "abc")), [])

    def test_or_and_and(self):
        self.assertEqual(
            self.ids(Or(Eq(Colnames.Owner, 5), Eq(Colnames.Owner, 0))), ["a", "b"]
        )
        self.assertEqual(
            self.ids(And(Eq(Colnames.Name, "x"), Eq(Colnames.ObjectId, "o2"))), ["c"]
        )

    def test_quotes_in_a_value_are_data_not_sql(self):
        self.assertEqual(self.ids(Eq(Colnames.Name, "x' OR '1'='1")), [])

    def test_postgres_gets_bound_parameters_without_casts_on_integers(self):
        clause = Eq(Colnames.Owner, "5").clause(Row)
        sql = str(clause.compile(dialect=postgresql.dialect()))
        self.assertIn("id_owner = %(id_owner_1)s", sql)
        self.assertNotIn("'5'", sql)


if __name__ == "__main__":
    unittest.main()
