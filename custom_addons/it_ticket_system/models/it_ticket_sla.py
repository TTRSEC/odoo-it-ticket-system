from datetime import datetime, time, timedelta

from odoo import api, fields, models


class ItTicketSla(models.Model):
    _name = "it.ticket.sla"
    _description = "IT Ticket SLA Policy"
    _order = "sequence, name"

    name = fields.Char(string="SLA Policy Name", required=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
    )
    sequence = fields.Integer(string="Sequence", default=10)
    active = fields.Boolean(string="Active", default=True)
    description = fields.Text(string="Description")

    team_id = fields.Many2one("it.ticket.team", string="Team")
    category_ids = fields.Many2many(
        "it.ticket.category",
        string="Categories",
        help="Leave empty to apply to all categories",
    )
    severity = fields.Selection(
        [
            ("low", "Low"),
            ("medium", "Medium"),
            ("high", "High"),
            ("critical", "Critical"),
        ],
        string="Minimum Severity",
        help="SLA applies when severity is this level or higher",
    )
    priority = fields.Selection(
        [
            ("0", "Normal"),
            ("1", "Low"),
            ("2", "High"),
            ("3", "Urgent"),
        ],
        string="Minimum Priority",
    )

    max_response_hours = fields.Float(
        string="Max Response Time (hours)",
        required=True,
        default=4.0,
        help="Maximum time to provide the first response",
    )
    max_resolution_hours = fields.Float(
        string="Max Resolution Time (hours)",
        required=True,
        default=24.0,
        help="Maximum time to resolve the ticket",
    )

    workday_start_hour = fields.Float(default=9.0)
    workday_end_hour = fields.Float(default=18.0)
    work_monday = fields.Boolean(default=True)
    work_tuesday = fields.Boolean(default=True)
    work_wednesday = fields.Boolean(default=True)
    work_thursday = fields.Boolean(default=True)
    work_friday = fields.Boolean(default=True)
    work_saturday = fields.Boolean(default=False)
    work_sunday = fields.Boolean(default=False)
    holiday_ids = fields.Many2many(
        "it.ticket.holiday",
        "it_ticket_sla_holiday_rel",
        "sla_id",
        "holiday_id",
        string="Holiday Calendar",
    )

    escalation_user_ids = fields.Many2many(
        "res.users",
        "it_ticket_sla_escalation_user_rel",
        "sla_id",
        "user_id",
        string="Escalation Recipients",
        domain="[('is_it_support', '=', True)]",
        help="Users notified when SLA is at risk or failed.",
    )
    escalate_to_team_leader = fields.Boolean(default=True)

    def _is_workday(self, target_date):
        self.ensure_one()
        weekday_map = {
            0: self.work_monday,
            1: self.work_tuesday,
            2: self.work_wednesday,
            3: self.work_thursday,
            4: self.work_friday,
            5: self.work_saturday,
            6: self.work_sunday,
        }
        if not weekday_map.get(target_date.weekday(), False):
            return False

        return target_date not in set(self.holiday_ids.mapped("date"))

    def _day_window(self, target_date):
        self.ensure_one()
        start_dt = datetime.combine(target_date, time.min) + timedelta(
            hours=self.workday_start_hour
        )
        end_dt = datetime.combine(target_date, time.min) + timedelta(
            hours=self.workday_end_hour
        )
        if end_dt <= start_dt:
            end_dt = start_dt + timedelta(hours=1)
        return start_dt, end_dt

    def add_business_hours(self, start_dt, hours):
        self.ensure_one()
        if hours <= 0:
            return start_dt

        current = start_dt
        remaining_seconds = hours * 3600.0

        while remaining_seconds > 0:
            if not self._is_workday(current.date()):
                current = datetime.combine(current.date() + timedelta(days=1), time.min)
                continue

            day_start, day_end = self._day_window(current.date())
            if current < day_start:
                current = day_start
            if current >= day_end:
                current = datetime.combine(current.date() + timedelta(days=1), time.min)
                continue

            available = (day_end - current).total_seconds()
            step = min(available, remaining_seconds)
            current += timedelta(seconds=step)
            remaining_seconds -= step

            if remaining_seconds > 0 and current >= day_end:
                current = datetime.combine(current.date() + timedelta(days=1), time.min)

        return current

    @api.model
    def find_matching_sla(self, ticket):
        domain = [
            ("active", "=", True),
            "|",
            ("company_id", "=", False),
            ("company_id", "=", ticket.company_id.id),
        ]

        if ticket.team_id:
            domain = [
                "|",
                ("team_id", "=", ticket.team_id.id),
                ("team_id", "=", False),
            ] + domain

        sla_records = self.search(domain, order="sequence asc")

        severity_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        ticket_sev = severity_order.get(ticket.severity, 0)
        ticket_pri = int(ticket.priority or "0")

        for sla in sla_records:
            if sla.category_ids and ticket.category_id not in sla.category_ids:
                continue
            if sla.severity:
                sla_sev = severity_order.get(sla.severity, 0)
                if ticket_sev < sla_sev:
                    continue
            if sla.priority:
                sla_pri = int(sla.priority)
                if ticket_pri < sla_pri:
                    continue
            return sla
        return self.env["it.ticket.sla"]
