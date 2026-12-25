from odoo import api, fields, models


class ItTicketTeam(models.Model):
    _name = "it.ticket.team"
    _description = "IT Support Team"
    _inherit = ["mail.thread"]
    _order = "sequence, name"

    name = fields.Char(string="Team Name", required=True, tracking=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
    )
    sequence = fields.Integer(string="Sequence", default=10)
    description = fields.Text(string="Description")
    active = fields.Boolean(string="Active", default=True)
    color = fields.Integer(string="Color Index")

    leader_id = fields.Many2one(
        "res.users",
        string="Team Leader",
        domain="[('is_it_support', '=', True)]",
        tracking=True,
    )
    member_ids = fields.Many2many(
        "res.users",
        "it_ticket_team_member_rel",
        "team_id",
        "user_id",
        string="Members",
        domain="[('is_it_support', '=', True)]",
    )
    alias_email = fields.Char(
        string="Email Alias",
        help="Incoming emails to this address will create tickets for this team",
    )

    # ── Computed ─────────────────────────────────────────────────────
    ticket_count = fields.Integer(
        string="Open Tickets", compute="_compute_ticket_stats"
    )
    ticket_count_all = fields.Integer(
        string="Total Tickets", compute="_compute_ticket_stats"
    )
    unassigned_count = fields.Integer(
        string="Unassigned", compute="_compute_ticket_stats"
    )
    overdue_count = fields.Integer(
        string="Overdue", compute="_compute_ticket_stats"
    )

    def _compute_ticket_stats(self):
        for team in self:
            tickets = self.env["it.helpdesk.ticket"].search(
                [("team_id", "=", team.id)]
            )
            open_tickets = tickets.filtered(
                lambda t: t.state not in ("closed", "cancelled")
            )
            team.ticket_count_all = len(tickets)
            team.ticket_count = len(open_tickets)
            team.unassigned_count = len(
                open_tickets.filtered(lambda t: not t.assigned_it_user_id)
            )
            team.overdue_count = len(
                open_tickets.filtered(lambda t: t.is_overdue)
            )

    # ── Assignment helper ────────────────────────────────────────────
    def _get_next_available_member(self, excluded_ids=None, company=None):
        """Pick the available member with the fewest open tickets.

        Counts run with sudo: a requester can only read their own tickets, so
        their counts would show a busy member as idle.
        """
        excluded_ids = excluded_ids or []
        available = self.member_ids.filtered(
            lambda u: u.is_it_support
            and u.it_available
            and u.id not in excluded_ids
            and (not company or company in u.sudo().company_ids)
        )
        if not available:
            return self.env["res.users"]

        ticket_model = self.env["it.helpdesk.ticket"].sudo()
        best_user = None
        min_count = float("inf")
        for user in available:
            count = ticket_model.search_count(
                [
                    ("assigned_it_user_id", "=", user.id),
                    ("state", "not in", ["resolved", "closed", "cancelled"]),
                ]
            )
            if count < min_count:
                min_count = count
                best_user = user
        return best_user or self.env["res.users"]

    def action_view_team_tickets(self):
        """Open tickets for this team."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": f"{self.name} — Tickets",
            "res_model": "it.helpdesk.ticket",
            "view_mode": "kanban,list,form",
            "domain": [("team_id", "=", self.id)],
            "context": {"default_team_id": self.id},
        }

    _sql_constraints = [
        ("name_company_unique", "UNIQUE(name, company_id)", "Team name must be unique per company!"),
    ]
