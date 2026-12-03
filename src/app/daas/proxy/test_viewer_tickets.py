import unittest

from app.daas.proxy.viewer_tickets import MAX_PENDING_TICKETS, ViewerTickets


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class ViewerTicketsTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.tickets = ViewerTickets(lifetime=60, clock=self.clock)

    def test_a_ticket_gives_the_instance(self):
        ticket = self.tickets.issue("inst-1")
        self.assertEqual(self.tickets.redeem(ticket), "inst-1")

    def test_a_ticket_works_once(self):
        ticket = self.tickets.issue("inst-1")
        self.tickets.redeem(ticket)
        self.assertIsNone(self.tickets.redeem(ticket))

    def test_an_old_ticket_is_refused(self):
        ticket = self.tickets.issue("inst-1")
        self.clock.now += 61
        self.assertIsNone(self.tickets.redeem(ticket))

    def test_a_ticket_just_inside_the_lifetime_works(self):
        ticket = self.tickets.issue("inst-1")
        self.clock.now += 59
        self.assertEqual(self.tickets.redeem(ticket), "inst-1")

    def test_an_unknown_ticket_is_refused(self):
        self.assertIsNone(self.tickets.redeem("nope"))
        self.assertIsNone(self.tickets.redeem(""))

    def test_tickets_differ_and_are_long(self):
        a, b = self.tickets.issue("inst-1"), self.tickets.issue("inst-1")
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 40)

    def test_unused_tickets_do_not_pile_up(self):
        first = self.tickets.issue("inst-0")
        for i in range(MAX_PENDING_TICKETS):
            self.tickets.issue(f"inst-{i}")
        self.assertIsNone(self.tickets.redeem(first))
        self.assertLessEqual(len(self.tickets._pending), MAX_PENDING_TICKETS)

    def test_expired_tickets_are_dropped_when_a_new_one_is_issued(self):
        self.tickets.issue("inst-1")
        self.clock.now += 120
        self.tickets.issue("inst-2")
        self.assertEqual(len(self.tickets._pending), 1)
