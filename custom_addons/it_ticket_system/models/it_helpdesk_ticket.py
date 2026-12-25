from datetime import timedelta
import base64

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ItHelpdeskTicket(models.Model):
    _name = "it.helpdesk.ticket"
    _description = "IT Helpdesk Ticket"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "priority desc, create_date desc"

    ticket_number = fields.Char(string="Ticket #", readonly=True, copy=False, default="New")

    name = fields.Char(string="Title", required=True, tracking=True)
    description = fields.Html(string="Description")
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
        tracking=True,
    )

    category_id = fields.Many2one(
        "it.ticket.category",
        string="Category",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        tracking=True,
    )
    tag_ids = fields.Many2many(
        "it.ticket.tag",
        string="Tags",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )

    priority = fields.Selection(
        [("0", "Normal"), ("1", "Low"), ("2", "High"), ("3", "Urgent")],
        string="Priority",
        default="0",
        tracking=True,
    )
    severity = fields.Selection(
        [
            ("low", "Low"),
            ("medium", "Medium"),
            ("high", "High"),
            ("critical", "Critical"),
        ],
        string="Severity",
        default="medium",
        required=True,
        tracking=True,
    )

    team_id = fields.Many2one(
        "it.ticket.team",
        string="Team",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        tracking=True,
    )
    routing_rule_id = fields.Many2one(
        "it.ticket.routing.rule", string="Routing Rule", readonly=True, copy=False
    )
    requester_id = fields.Many2one(
        "res.users",
        string="Requester",
        required=True,
        default=lambda self: self.env.user,
        readonly=True,
        tracking=True,
    )
    assigned_it_user_id = fields.Many2one(
        "res.users",
        string="Assigned IT",
        domain="[('is_it_support', '=', True), ('company_ids', 'in', company_id)]",
        tracking=True,
    )

    state = fields.Selection(
        [
            ("new", "New"),
            ("in_progress", "In Progress"),
            ("waiting", "Waiting"),
            ("resolved", "Resolved"),
            ("closed", "Closed"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="new",
        required=True,
        tracking=True,
        group_expand="_group_expand_states",
    )
    kanban_state = fields.Selection(
        [("normal", "In Progress"), ("done", "Ready"), ("blocked", "Blocked")],
        string="Kanban State",
        default="normal",
    )

    sla_id = fields.Many2one(
        "it.ticket.sla",
        string="SLA Policy",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        readonly=True,
        copy=False,
    )
    sla_status = fields.Selection(
        [("on_track", "On Track"), ("at_risk", "At Risk"), ("failed", "Failed")],
        string="SLA Status",
        compute="_compute_sla_status",
        store=True,
    )
    sla_deadline_response = fields.Datetime(string="SLA Response Deadline", readonly=True, copy=False)
    sla_deadline_resolution = fields.Datetime(string="SLA Resolution Deadline", readonly=True, copy=False)
    sla_pause_seconds = fields.Float(string="SLA Pause Seconds", default=0.0, readonly=True, copy=False)
    sla_paused_at = fields.Datetime(string="SLA Paused At", readonly=True, copy=False)
    sla_risk_notified = fields.Boolean(default=False, copy=False)
    sla_failed_notified = fields.Boolean(default=False, copy=False)

    deadline = fields.Datetime(string="Deadline", tracking=True)
    response_date = fields.Datetime(string="First Response Date", readonly=True, copy=False)
    resolution_date = fields.Datetime(string="Resolution Date", readonly=True, copy=False)
    closed_date = fields.Datetime(string="Closed Date", readonly=True, copy=False)
    time_to_respond = fields.Float(string="Response Time (hours)", compute="_compute_time_metrics", store=True)
    time_to_resolve = fields.Float(string="Resolution Time (hours)", compute="_compute_time_metrics", store=True)
    is_overdue = fields.Boolean(string="Overdue", compute="_compute_is_overdue", search="_search_is_overdue")

    internal_notes = fields.Html(
        string="Internal Notes",
        help="Notes visible only to IT staff",
        groups="it_ticket_system.group_it_support,base.group_system",
    )
    resolution_notes = fields.Html(string="Resolution Notes", help="What was done to resolve the issue")

    attachment_ids = fields.Many2many(
        "ir.attachment",
        "it_ticket_attachment_rel",
        "ticket_id",
        "attachment_id",
        string="Attachments",
    )
    attachment_count = fields.Integer(string="Attachment Count", compute="_compute_attachment_count")

    color = fields.Integer(string="Color Index")

    _sql_constraints = [
        ("ticket_number_unique", "UNIQUE(ticket_number)", "Ticket number must be unique!"),
    ]

    @api.depends("create_date", "response_date", "resolution_date")
    def _compute_time_metrics(self):
        for ticket in self:
            if ticket.response_date and ticket.create_date:
                delta = ticket.response_date - ticket.create_date
                ticket.time_to_respond = delta.total_seconds() / 3600.0
            else:
                ticket.time_to_respond = 0.0

            if ticket.resolution_date and ticket.create_date:
                delta = ticket.resolution_date - ticket.create_date
                ticket.time_to_resolve = delta.total_seconds() / 3600.0
            else:
                ticket.time_to_resolve = 0.0

    @api.depends("deadline", "sla_deadline_resolution", "state")
    def _compute_is_overdue(self):
        now = fields.Datetime.now()
        for ticket in self:
            if ticket.state in ("resolved", "closed", "cancelled"):
                ticket.is_overdue = False
                continue
            effective_deadline = ticket.deadline or ticket.sla_deadline_resolution
            ticket.is_overdue = bool(effective_deadline and effective_deadline < now)

    def _search_is_overdue(self, operator, value):
        now = fields.Datetime.now()
        if (operator == "=" and value) or (operator == "!=" and not value):
            return [
                "|",
                ("deadline", "<", now),
                ("sla_deadline_resolution", "<", now),
                ("state", "not in", ["resolved", "closed", "cancelled"]),
            ]
        return [
            "&",
            "|",
            ("deadline", ">=", now),
            ("deadline", "=", False),
            "|",
            ("sla_deadline_resolution", ">=", now),
            ("sla_deadline_resolution", "=", False),
        ]

    @api.depends(
        "sla_deadline_response",
        "sla_deadline_resolution",
        "response_date",
        "resolution_date",
        "state",
    )
    def _compute_sla_status(self):
        now = fields.Datetime.now()
        for ticket in self:
            if not ticket.sla_id:
                ticket.sla_status = False
                continue

            if ticket.state in ("cancelled",):
                ticket.sla_status = False
                continue

            pause_seconds = ticket.sla_pause_seconds or 0.0
            if ticket.state == "waiting" and ticket.sla_paused_at:
                pause_seconds += max((now - ticket.sla_paused_at).total_seconds(), 0.0)

            effective_response_deadline = (
                ticket.sla_deadline_response + timedelta(seconds=pause_seconds)
                if ticket.sla_deadline_response
                else False
            )
            effective_resolution_deadline = (
                ticket.sla_deadline_resolution + timedelta(seconds=pause_seconds)
                if ticket.sla_deadline_resolution
                else False
            )

            response_failed = (
                effective_response_deadline
                and not ticket.response_date
                and effective_response_deadline < now
            )
            resolution_failed = (
                effective_resolution_deadline
                and ticket.state not in ("resolved", "closed")
                and effective_resolution_deadline < now
            )
            response_late = (
                ticket.response_date
                and effective_response_deadline
                and ticket.response_date > effective_response_deadline
            )
            resolution_late = (
                ticket.resolution_date
                and effective_resolution_deadline
                and ticket.resolution_date > effective_resolution_deadline
            )

            if response_failed or resolution_failed or response_late or resolution_late:
                ticket.sla_status = "failed"
            elif ticket.state in ("resolved", "closed"):
                ticket.sla_status = "on_track"
            else:
                at_risk = False
                if effective_response_deadline and not ticket.response_date:
                    total = max((effective_response_deadline - ticket.create_date).total_seconds(), 0.0)
                    remaining = (effective_response_deadline - now).total_seconds()
                    if total > 0 and remaining / total < 0.2:
                        at_risk = True
                if effective_resolution_deadline:
                    total = max((effective_resolution_deadline - ticket.create_date).total_seconds(), 0.0)
                    remaining = (effective_resolution_deadline - now).total_seconds()
                    if total > 0 and remaining / total < 0.2:
                        at_risk = True
                ticket.sla_status = "at_risk" if at_risk else "on_track"

    def _compute_attachment_count(self):
        for ticket in self:
            ticket.attachment_count = len(ticket.attachment_ids)

    @api.model
    def _group_expand_states(self, states, domain):
        return [key for key, _val in type(self).state.selection]

    def _apply_sla(self):
        SLA = self.env["it.ticket.sla"]
        for ticket in self:
            sla = SLA.find_matching_sla(ticket)
            if not sla:
                continue
            create_dt = ticket.create_date or fields.Datetime.now()
            vals = {
                "sla_id": sla.id,
                "sla_deadline_response": sla.add_business_hours(create_dt, sla.max_response_hours),
                "sla_deadline_resolution": sla.add_business_hours(create_dt, sla.max_resolution_hours),
                "sla_pause_seconds": 0.0,
                "sla_paused_at": False,
                "sla_risk_notified": False,
                "sla_failed_notified": False,
            }
            if not ticket.deadline:
                vals["deadline"] = vals["sla_deadline_resolution"]
            ticket.with_context(skip_routing_rule=True).write(vals)

    @api.model
    def _next_available_it_user(self, excluded_user_ids=None, team=None, company=None):
        excluded_user_ids = excluded_user_ids or []

        if team and team.member_ids:
            return team._get_next_available_member(
                excluded_ids=excluded_user_ids, company=team.company_id or company
            )

        domain = [
            ("is_it_support", "=", True),
            ("it_available", "=", True),
            ("active", "=", True),
        ]
        target_company = team.company_id if team and team.company_id else company
        if target_company:
            domain.append(("company_ids", "in", [target_company.id]))
        if excluded_user_ids:
            domain.append(("id", "not in", excluded_user_ids))
        return self.env["res.users"].search(domain, order="id asc", limit=1)

    def _validate_and_assign_it_user(self, vals, ticket=None):
        assigned_id = vals.get("assigned_it_user_id")
        team_id = vals.get("team_id")
        team = self.env["it.ticket.team"].browse(team_id) if team_id else (ticket and ticket.team_id)
        company = (
            self.env["res.company"].browse(vals.get("company_id"))
            or (ticket and ticket.company_id)
            or (team and team.company_id)
            or self.env.company
        )

        assigned_user = self.env["res.users"].browse(assigned_id) if assigned_id else self.env["res.users"]
        if assigned_user and (not assigned_user.is_it_support or not assigned_user.it_available):
            fallback_user = self._next_available_it_user(
                excluded_user_ids=[assigned_user.id], team=team, company=company
            )
            if fallback_user:
                vals["assigned_it_user_id"] = fallback_user.id
            else:
                raise ValidationError(
                    "Selected IT user is not available and no alternative IT user is available."
                )
        elif not assigned_user:
            fallback_user = self._next_available_it_user(team=team, company=company)
            if fallback_user:
                vals["assigned_it_user_id"] = fallback_user.id

    def _apply_routing_rule(self):
        Rule = self.env["it.ticket.routing.rule"]
        for ticket in self:
            rules = Rule.search(
                [
                    ("active", "=", True),
                    "|",
                    ("company_id", "=", False),
                    ("company_id", "=", ticket.company_id.id),
                ],
                order="sequence asc, id asc",
            )
            rule = Rule._first_matching_rule(rules, ticket)
            if not rule:
                continue

            vals = {"routing_rule_id": rule.id}
            if ticket.team_id != rule.team_id:
                vals["team_id"] = rule.team_id.id
            ticket.with_context(skip_routing_rule=True).write(vals)

            fallback_user = ticket._next_available_it_user(team=ticket.team_id, company=ticket.company_id)
            if fallback_user and (
                not ticket.assigned_it_user_id
                or not ticket.assigned_it_user_id.it_available
                or (
                    ticket.team_id.member_ids
                    and ticket.assigned_it_user_id not in ticket.team_id.member_ids
                )
            ):
                ticket.with_context(skip_routing_rule=True).write({"assigned_it_user_id": fallback_user.id})

    @api.onchange("team_id")
    def _onchange_team_id(self):
        if self.team_id and self.team_id.leader_id and not self.assigned_it_user_id:
            self.assigned_it_user_id = self.team_id.leader_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault("company_id", self.env.company.id)
            if vals.get("ticket_number", "New") == "New":
                vals["ticket_number"] = self.env["ir.sequence"].next_by_code("it.helpdesk.ticket") or "New"
            self._validate_and_assign_it_user(vals)

        records = super().create(vals_list)

        for record in records:
            if record.requester_id.partner_id:
                record.message_subscribe(partner_ids=[record.requester_id.partner_id.id])

        records._apply_routing_rule()
        records._apply_sla()
        records._send_email_notification("it_ticket_system.mail_template_ticket_created")
        return records

    def write(self, vals):
        if self.env.context.get("skip_waiting_pause_sync"):
            return super().write(vals)

        previous_state = {ticket.id: ticket.state for ticket in self}
        if "assigned_it_user_id" in vals:
            self._validate_and_assign_it_user(vals, ticket=self[:1])

        new_state = vals.get("state")
        if new_state:
            now = fields.Datetime.now()
            if new_state == "in_progress":
                for ticket in self:
                    if not ticket.response_date:
                        vals.setdefault("response_date", now)
            elif new_state == "resolved":
                vals.setdefault("resolution_date", now)
            elif new_state == "closed":
                vals.setdefault("closed_date", now)

        result = super().write(vals)

        if "state" in vals:
            now = fields.Datetime.now()
            for ticket in self:
                old_state = previous_state.get(ticket.id)
                curr_state = ticket.state
                if old_state != "waiting" and curr_state == "waiting" and not ticket.sla_paused_at:
                    ticket.with_context(skip_waiting_pause_sync=True).write({"sla_paused_at": now})
                elif old_state == "waiting" and curr_state != "waiting" and ticket.sla_paused_at:
                    delta = max((now - ticket.sla_paused_at).total_seconds(), 0.0)
                    ticket.with_context(skip_waiting_pause_sync=True).write(
                        {
                            "sla_pause_seconds": (ticket.sla_pause_seconds or 0.0) + delta,
                            "sla_paused_at": False,
                        }
                    )
                if curr_state in ("resolved", "closed", "cancelled"):
                    ticket.with_context(skip_waiting_pause_sync=True).write({"sla_paused_at": False})

        if any(k in vals for k in ("category_id", "severity", "priority", "team_id")):
            self._apply_sla()

        if (
            not self.env.context.get("skip_routing_rule")
            and any(k in vals for k in ("category_id", "name", "description", "requester_id"))
        ):
            self._apply_routing_rule()

        if "assigned_it_user_id" in vals and vals.get("assigned_it_user_id"):
            self._send_email_notification("it_ticket_system.mail_template_ticket_assigned")
        if "state" in vals and vals.get("state") == "resolved":
            self._send_email_notification("it_ticket_system.mail_template_ticket_resolved")

        return result

    @api.model
    def _cron_sla_escalation(self):
        tickets = self.search(
            [
                ("state", "in", ["new", "in_progress", "waiting"]),
                ("sla_id", "!=", False),
            ]
        )
        # sla_status is stored and depends on the clock, so recompute it first.
        self.env.add_to_compute(self._fields["sla_status"], tickets)
        tickets = tickets.filtered(lambda t: t.sla_status in ("at_risk", "failed"))
        for ticket in tickets:
            partner_ids = ticket._get_escalation_partner_ids()
            if ticket.sla_status == "at_risk" and not ticket.sla_risk_notified:
                ticket.message_post(
                    body="SLA riski: Bu kayit SLA suresine yaklasmistir.",
                    subtype_xmlid="mail.mt_note",
                    partner_ids=partner_ids,
                )
                ticket.sudo().write({"sla_risk_notified": True})
            elif ticket.sla_status == "failed" and not ticket.sla_failed_notified:
                ticket.message_post(
                    body="SLA ihlali: Bu kayit SLA suresini asmistir.",
                    subtype_xmlid="mail.mt_note",
                    partner_ids=partner_ids,
                )
                ticket.sudo().write({"sla_failed_notified": True})

    def _get_escalation_partner_ids(self):
        self.ensure_one()
        partners = self.env["res.partner"]
        if self.sla_id.escalate_to_team_leader and self.team_id.leader_id.partner_id:
            partners |= self.team_id.leader_id.partner_id
        partners |= self.sla_id.escalation_user_ids.mapped("partner_id")
        return partners.ids

    def _send_email_notification(self, template_xmlid):
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template:
            return
        for ticket in self:
            try:
                template.send_mail(ticket.id, force_send=False)
            except Exception:
                continue

    @api.model
    def message_new(self, msg_dict, custom_values=None):
        custom_values = dict(custom_values or {})
        recipients = ",".join(filter(None, [msg_dict.get("to", ""), msg_dict.get("cc", "")])).lower()

        if "team_id" not in custom_values and recipients:
            teams = self.env["it.ticket.team"].search([("alias_email", "!=", False)])
            for team in teams:
                if team.alias_email and team.alias_email.lower() in recipients:
                    custom_values["team_id"] = team.id
                    break

        author_id = msg_dict.get("author_id")
        if author_id and "requester_id" not in custom_values:
            user = self.env["res.users"].search([("partner_id", "=", author_id)], limit=1)
            if user:
                custom_values["requester_id"] = user.id

        custom_values.setdefault("name", msg_dict.get("subject") or "Email Ticket")
        custom_values.setdefault("description", msg_dict.get("body") or "")

        ticket = super().message_new(msg_dict, custom_values=custom_values)

        for filename, content in msg_dict.get("attachments", []):
            if not filename or not content:
                continue
            attachment = self.env["ir.attachment"].create(
                {
                    "name": filename,
                    "datas": base64.b64encode(content),
                    "res_model": ticket._name,
                    "res_id": ticket.id,
                    "type": "binary",
                }
            )
            ticket.write({"attachment_ids": [(4, attachment.id)]})

        return ticket

    def action_start(self):
        self.write({"state": "in_progress"})

    def action_wait(self):
        self.write({"state": "waiting"})

    def action_resolve(self):
        self.write({"state": "resolved"})

    def action_close(self):
        self.write({"state": "closed"})

    def action_cancel(self):
        self.write({"state": "cancelled"})

    def action_reopen(self):
        self.write({"state": "new", "resolution_date": False, "closed_date": False})

    def action_view_attachments(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Attachments",
            "res_model": "ir.attachment",
            "view_mode": "kanban,list,form",
            "domain": [("id", "in", self.attachment_ids.ids)],
            "context": {"default_res_model": self._name, "default_res_id": self.id},
        }

    @api.depends("ticket_number", "name")
    def _compute_display_name(self):
        for ticket in self:
            if ticket.ticket_number and ticket.ticket_number != "New":
                ticket.display_name = f"[{ticket.ticket_number}] {ticket.name}"
            else:
                ticket.display_name = ticket.name or ""
