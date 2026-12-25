from odoo import fields, models


class ItTicketCategory(models.Model):
    _name = "it.ticket.category"
    _description = "IT Ticket Category"
    _order = "sequence, name"

    name = fields.Char(string="Category Name", required=True, translate=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
    )
    sequence = fields.Integer(string="Sequence", default=10)
    description = fields.Text(string="Description")
    color = fields.Integer(string="Color Index")
    active = fields.Boolean(string="Active", default=True)
    ticket_count = fields.Integer(
        string="Ticket Count", compute="_compute_ticket_count"
    )

    def _compute_ticket_count(self):
        ticket_data = self.env["it.helpdesk.ticket"].read_group(
            [("category_id", "in", self.ids)],
            ["category_id"],
            ["category_id"],
        )
        mapped = {d["category_id"][0]: d["category_id_count"] for d in ticket_data}
        for rec in self:
            rec.ticket_count = mapped.get(rec.id, 0)

    _sql_constraints = [
        ("name_company_unique", "UNIQUE(name, company_id)", "Category name must be unique per company!"),
    ]
