from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    is_it_support = fields.Boolean(string="IT Staff", default=False)
    it_available = fields.Boolean(string="IT Available", default=True)

    def _sync_it_ticket_groups(self):
        group_requester = self.env.ref("it_ticket_system.group_it_requester", raise_if_not_found=False)
        group_support = self.env.ref("it_ticket_system.group_it_support", raise_if_not_found=False)
        if not group_requester or not group_support:
            return

        for user in self:
            # Portal and public users cannot hold a group that implies base.group_user.
            if user.share or user.has_group("base.group_system"):
                continue
            if user.is_it_support:
                user.sudo().write(
                    {
                        "groups_id": [
                            (4, group_support.id),
                            (3, group_requester.id),
                        ]
                    }
                )
            else:
                user.sudo().write(
                    {
                        "groups_id": [
                            (4, group_requester.id),
                            (3, group_support.id),
                        ]
                    }
                )

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        users._sync_it_ticket_groups()
        return users

    def write(self, vals):
        previous = {
            user.id: {
                "is_it_support": user.is_it_support,
                "it_available": user.it_available,
            }
            for user in self
        }
        result = super().write(vals)
        if "it_available" in vals or "is_it_support" in vals:
            self._sync_it_ticket_groups()
            ticket_model = self.env["it.helpdesk.ticket"]
            closed_states = ["resolved", "closed", "cancelled"]

            users_released_from_queue = self.filtered(
                lambda user: previous.get(user.id, {}).get("is_it_support")
                and (
                    not user.is_it_support
                    or not user.it_available
                )
            )
            for user in users_released_from_queue:
                tickets = ticket_model.search(
                    [
                        ("assigned_it_user_id", "=", user.id),
                        ("state", "not in", closed_states),
                    ]
                )
                for ticket in tickets:
                    fallback_user = ticket._next_available_it_user(
                        excluded_user_ids=[user.id], team=ticket.team_id, company=ticket.company_id
                    )
                    if fallback_user:
                        ticket.write({"assigned_it_user_id": fallback_user.id})
                    else:
                        ticket.write({"assigned_it_user_id": False})

            users_newly_available = self.filtered(
                lambda user: user.is_it_support
                and user.it_available
                and not (
                    previous.get(user.id, {}).get("is_it_support")
                    and previous.get(user.id, {}).get("it_available")
                )
            )
            if users_newly_available:
                unassigned_tickets = ticket_model.search(
                    [
                        ("assigned_it_user_id", "=", False),
                        ("state", "not in", closed_states),
                    ],
                    order="priority desc, create_date asc",
                )
                for ticket in unassigned_tickets:
                    fallback_user = ticket._next_available_it_user(team=ticket.team_id, company=ticket.company_id)
                    if fallback_user:
                        ticket.write({"assigned_it_user_id": fallback_user.id})
        return result
