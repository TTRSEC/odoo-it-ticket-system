from odoo import fields, models


class ItTicketRoutingRule(models.Model):
    _name = "it.ticket.routing.rule"
    _description = "IT Ticket Routing Rule"
    _order = "sequence, id"

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
    )

    category_id = fields.Many2one("it.ticket.category", string="Category")
    team_id = fields.Many2one("it.ticket.team", string="Target Team", required=True)

    location_keyword = fields.Char(
        string="Location Keyword",
        help="Match against requester city/country and ticket text.",
    )
    application_keyword = fields.Char(
        string="Application Keyword",
        help="Match against ticket title and description.",
    )

    def _matches_ticket(self, ticket):
        self.ensure_one()

        if self.category_id and ticket.category_id != self.category_id:
            return False

        text = f"{ticket.name or ''} {ticket.description or ''}".lower()
        location_pool = (
            f"{ticket.requester_id.partner_id.city or ''} "
            f"{ticket.requester_id.partner_id.country_id.name or ''} "
            f"{text}"
        ).lower()

        if self.location_keyword and self.location_keyword.lower() not in location_pool:
            return False

        if self.application_keyword and self.application_keyword.lower() not in text:
            return False

        return True

    @classmethod
    def _first_matching_rule(cls, records, ticket):
        for rule in records:
            if rule._matches_ticket(ticket):
                return rule
        return False
