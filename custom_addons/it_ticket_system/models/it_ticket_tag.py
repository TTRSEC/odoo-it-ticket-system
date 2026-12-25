from odoo import fields, models


class ItTicketTag(models.Model):
    _name = "it.ticket.tag"
    _description = "IT Ticket Tag"
    _order = "name"

    name = fields.Char(string="Tag Name", required=True, translate=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
    )
    color = fields.Integer(string="Color Index")

    _sql_constraints = [
        ("name_company_unique", "UNIQUE(name, company_id)", "Tag name must be unique per company!"),
    ]
