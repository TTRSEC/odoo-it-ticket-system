from odoo import fields, models


class ItTicketHoliday(models.Model):
    _name = "it.ticket.holiday"
    _description = "IT Ticket Holiday"
    _order = "date"

    name = fields.Char(string="Holiday Name", required=True)
    date = fields.Date(string="Date", required=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [
        (
            "holiday_company_date_unique",
            "UNIQUE(company_id, date)",
            "A holiday already exists for this company and date.",
        ),
    ]
