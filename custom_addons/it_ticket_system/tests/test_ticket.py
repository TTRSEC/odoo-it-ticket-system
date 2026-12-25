from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestItTicket(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.alice = new_test_user(cls.env, "it_alice", groups="base.group_user")
        cls.bob = new_test_user(cls.env, "it_bob", groups="base.group_user")
        cls.tech = new_test_user(cls.env, "it_tech", groups="base.group_user", is_it_support=True)
        cls.tech2 = new_test_user(cls.env, "it_tech2", groups="base.group_user", is_it_support=True)
        cls.team = cls.env["it.ticket.team"].create(
            {"name": "Test Team", "member_ids": [Command.set([cls.tech.id, cls.tech2.id])]}
        )

    def _ticket(self, user, **vals):
        vals = {"name": "Printer", "team_id": self.team.id, **vals}
        return self.env["it.helpdesk.ticket"].with_user(user).create(vals)

    def test_requester_reads_only_own_tickets(self):
        ticket = self._ticket(self.alice)
        with self.assertRaises(AccessError):
            ticket.with_user(self.bob).read(["name"])
        self.assertTrue(ticket.with_user(self.tech).read(["name"]))

    def test_user_without_ticket_group_is_restricted(self):
        ticket = self._ticket(self.alice)
        requester = self.env.ref("it_ticket_system.group_it_requester")
        self.bob.write({"groups_id": [Command.unlink(requester.id)]})
        with self.assertRaises(AccessError):
            ticket.with_user(self.bob).read(["name"])

    def test_internal_notes_hidden_from_requester(self):
        ticket = self._ticket(self.alice)
        with self.assertRaises(AccessError):
            ticket.with_user(self.alice).read(["internal_notes"])
        ticket.with_user(self.tech).read(["internal_notes"])

    def test_portal_user_can_be_created(self):
        user = new_test_user(self.env, "it_portal", groups="base.group_portal")
        self.assertTrue(user.share)

    def test_requester_assignment_uses_real_workload(self):
        self._ticket(self.bob, assigned_it_user_id=self.tech.id)
        self.assertEqual(self._ticket(self.alice).assigned_it_user_id, self.tech2)

    def test_reassignment_stays_in_company(self):
        other = self.env["res.company"].create({"name": "Other Co"})
        self.team.member_ids = [Command.set([self.tech.id, self.tech2.id])]
        self.tech2.write({"company_ids": [Command.set([other.id])], "company_id": other.id})
        ticket = self._ticket(self.alice, assigned_it_user_id=self.tech.id)
        self.tech.it_available = False
        self.assertNotEqual(ticket.assigned_it_user_id, self.tech2)

    def test_cron_escalates_after_time_passes(self):
        ticket = self._ticket(self.alice).sudo()
        self.assertTrue(ticket.sla_id)
        self.assertEqual(ticket.sla_status, "on_track")
        past = fields.Datetime.now() - timedelta(hours=1)
        self.env.flush_all()
        # Raw SQL keeps the stored status stale, as it is when time passes.
        self.env.cr.execute(
            "UPDATE it_helpdesk_ticket SET sla_deadline_response = %s WHERE id = %s", (past, ticket.id)
        )
        self.env.invalidate_all()
        self.env["it.helpdesk.ticket"]._cron_sla_escalation()
        self.assertEqual(ticket.sla_status, "failed")
        self.assertTrue(ticket.sla_failed_notified)
