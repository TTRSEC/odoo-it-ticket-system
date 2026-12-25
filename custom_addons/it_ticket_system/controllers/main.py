import base64
import os
from datetime import datetime

from odoo import fields, http
from odoo.http import request


OPEN_STATES = ("new", "in_progress", "waiting")
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
ALLOWED_ATTACHMENT_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".pdf",
    ".txt",
    ".log",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
}
STATE_ACTIONS = {
    "start": "action_start",
    "wait": "action_wait",
    "resolve": "action_resolve",
    "close": "action_close",
    "cancel": "action_cancel",
    "reopen": "action_reopen",
}
STATE_TRANSITIONS = {
    "new": {"start", "wait", "cancel"},
    "in_progress": {"wait", "resolve", "cancel"},
    "waiting": {"resolve", "cancel"},
    "resolved": {"close", "reopen"},
    "closed": {"reopen"},
    "cancelled": {"reopen"},
}


class ItTicketPortalController(http.Controller):

    def _is_admin(self):
        return request.env.user.has_group("base.group_system")

    def _is_it_staff(self):
        return self._is_admin() or bool(request.env.user.is_it_support)

    def _scope_domain(self):
        if self._is_admin():
            return []
        if self._is_it_staff():
            return []
        return [("requester_id", "=", request.env.user.id)]

    def _base_context(self):
        Ticket = request.env["it.helpdesk.ticket"]
        user = request.env.user
        scope = self._scope_domain()
        now = fields.Datetime.now()
        return {
            "user": user,
            "is_admin": self._is_admin(),
            "is_it_staff": self._is_it_staff(),
            "open_count": Ticket.search_count(scope + [("state", "in", OPEN_STATES)]),
            "my_count": Ticket.search_count(scope + [("requester_id", "=", user.id)]),
            "assigned_count": Ticket.search_count(
                scope + [("assigned_it_user_id", "=", user.id), ("state", "in", OPEN_STATES)]
            ),
            "overdue_count": Ticket.search_count(
                scope
                + [
                    ("state", "in", OPEN_STATES),
                    "|",
                    ("deadline", "<", now),
                    ("sla_deadline_resolution", "<", now),
                ]
            ),
            "now": now,
        }

    def _state_breakdown(self, ticket_model, domain):
        states = ("new", "in_progress", "waiting", "resolved", "closed", "cancelled")
        return {state: ticket_model.search_count(domain + [("state", "=", state)]) for state in states}

    def _can_access_ticket(self, ticket_id):
        Ticket = request.env["it.helpdesk.ticket"]
        return bool(Ticket.search_count(self._scope_domain() + [("id", "=", ticket_id)]))

    def _create_portal_attachments(self, ticket, files):
        errors = []
        for uploaded in files:
            filename = (uploaded.filename or "").strip()
            if not filename:
                continue
            ext = os.path.splitext(filename)[1].lower()
            if ext not in ALLOWED_ATTACHMENT_EXT:
                errors.append(f"{filename}: desteklenmeyen dosya turu")
                continue

            content = uploaded.read()
            if len(content) > MAX_ATTACHMENT_BYTES:
                errors.append(f"{filename}: 10MB limiti asildi")
                continue

            attachment = request.env["ir.attachment"].sudo().create(
                {
                    "name": filename,
                    "datas": base64.b64encode(content),
                    "res_model": "it.helpdesk.ticket",
                    "res_id": ticket.id,
                    "type": "binary",
                    "mimetype": uploaded.mimetype,
                }
            )
            ticket.sudo().write({"attachment_ids": [(4, attachment.id)]})
        return errors

    @http.route("/it", type="http", auth="user", website=False)
    def dashboard(self, **kwargs):
        Ticket = request.env["it.helpdesk.ticket"]
        Team = request.env["it.ticket.team"]
        user = request.env.user
        base_values = self._base_context()
        scope = self._scope_domain()
        today_start = datetime.now().strftime("%Y-%m-%d 00:00:00")
        my_domain = [("requester_id", "=", user.id)]
        is_it_staff = self._is_it_staff()

        dashboard_domain = scope if is_it_staff else my_domain
        state_counts = self._state_breakdown(Ticket, dashboard_domain)
        total_for_rate = max(sum(state_counts.values()), 1)
        completion_rate = int(((state_counts["resolved"] + state_counts["closed"]) / total_for_rate) * 100)

        top_attention_domain = dashboard_domain + [("state", "in", OPEN_STATES)]
        if is_it_staff:
            top_attention_domain += ["|", ("is_overdue", "=", True), ("sla_status", "in", ("failed", "at_risk"))]
        top_attention_tickets = Ticket.search(top_attention_domain, order="priority desc, deadline asc, create_date desc", limit=6)

        team_snapshots = []
        if is_it_staff:
            team_records = Team.sudo().search([]) if self._is_admin() else Team.search([("member_ids", "in", user.id)])
            for team in team_records:
                team_domain = dashboard_domain + [("team_id", "=", team.id)]
                team_open = Ticket.search_count(team_domain + [("state", "in", OPEN_STATES)])
                team_unassigned = Ticket.search_count(team_domain + [("state", "in", OPEN_STATES), ("assigned_it_user_id", "=", False)])
                team_overdue = Ticket.search_count(team_domain + [("state", "in", OPEN_STATES), ("is_overdue", "=", True)])
                team_snapshots.append(
                    {
                        "name": team.name,
                        "open": team_open,
                        "unassigned": team_unassigned,
                        "overdue": team_overdue,
                        "health": "risk" if team_overdue else "warn" if team_unassigned else "ok",
                    }
                )

        values = {
            **base_values,
            "availability_status": (kwargs.get("availability_status") or "").strip(),
            "total_count": Ticket.search_count(dashboard_domain),
            "critical_count": Ticket.search_count(scope + [("severity", "=", "critical"), ("state", "in", OPEN_STATES)]) if is_it_staff else 0,
            "unassigned_count": Ticket.search_count(scope + [("assigned_it_user_id", "=", False), ("state", "in", OPEN_STATES)]) if is_it_staff else 0,
            "sla_failed_count": Ticket.search_count(scope + [("sla_status", "=", "failed"), ("state", "not in", ("closed", "cancelled"))]) if is_it_staff else 0,
            "resolved_today_count": Ticket.search_count(scope + [("resolution_date", ">=", today_start), ("state", "in", ("resolved", "closed"))]) if is_it_staff else Ticket.search_count(my_domain + [("state", "in", ("resolved", "closed"))]),
            "recent_tickets": Ticket.search(dashboard_domain, order="create_date desc", limit=8),
            "teams": Team.sudo().search([]) if self._is_admin() else Team.search([("member_ids", "in", user.id)]),
            "my_open_count": Ticket.search_count(my_domain + [("state", "in", OPEN_STATES)]),
            "my_resolved_count": Ticket.search_count(my_domain + [("state", "in", ("resolved", "closed"))]),
            "state_counts": state_counts,
            "completion_rate": completion_rate,
            "sla_at_risk_count": Ticket.search_count(scope + [("sla_status", "=", "at_risk"), ("state", "in", OPEN_STATES)]) if is_it_staff else 0,
            "top_attention_tickets": top_attention_tickets,
            "team_snapshots": team_snapshots,
        }
        return request.render("it_ticket_system.portal_dashboard", values)

    @http.route("/it/me/availability", type="http", auth="user", website=False, methods=["POST"])
    def my_availability_update(self, **post):
        if not self._is_it_staff():
            return request.redirect("/it")

        desired = post.get("it_available")
        if desired not in ("0", "1"):
            return request.redirect("/it?availability_status=error")

        try:
            request.env.user.sudo().write({"it_available": desired == "1"})
            return request.redirect("/it?availability_status=updated")
        except Exception:
            return request.redirect("/it?availability_status=error")

    @http.route("/it/tickets", type="http", auth="user", website=False)
    def ticket_list(self, **kwargs):
        Ticket = request.env["it.helpdesk.ticket"]
        Category = request.env["it.ticket.category"]
        Team = request.env["it.ticket.team"]

        page = max(int(kwargs.get("page", 1) or 1), 1)
        limit = 20
        offset = (page - 1) * limit

        domain = self._scope_domain()
        search = (kwargs.get("search") or "").strip()
        state = (kwargs.get("state") or "").strip()
        severity = (kwargs.get("severity") or "").strip()
        priority = (kwargs.get("priority") or "").strip()
        team_id = (kwargs.get("team_id") or "").strip()
        view = (kwargs.get("view") or "all").strip()

        if search:
            domain += ["|", ("name", "ilike", search), ("ticket_number", "ilike", search)]
        if state:
            domain.append(("state", "=", state))
        if severity:
            domain.append(("severity", "=", severity))
        if priority:
            domain.append(("priority", "=", priority))
        if team_id.isdigit():
            domain.append(("team_id", "=", int(team_id)))
        if view == "mine":
            domain.append(("requester_id", "=", request.env.user.id))
        elif view == "assigned":
            domain.append(("assigned_it_user_id", "=", request.env.user.id))
        elif view == "open":
            domain.append(("state", "in", OPEN_STATES))

        total = Ticket.search_count(domain)
        tickets = Ticket.search(domain, order="priority desc, create_date desc", limit=limit, offset=offset)

        values = {
            **self._base_context(),
            "tickets": tickets,
            "search": search,
            "state": state,
            "severity": severity,
            "priority": priority,
            "team_id": team_id,
            "view": view,
            "page": page,
            "limit": limit,
            "total": total,
            "has_prev": page > 1,
            "has_next": (offset + limit) < total,
            "categories": Category.search([("active", "=", True)]),
            "teams": Team.search([("active", "=", True)]),
        }
        return request.render("it_ticket_system.portal_ticket_list", values)

    @http.route("/it/tickets/new", type="http", auth="user", website=False)
    def new_ticket_form(self, **kwargs):
        values = {
            **self._base_context(),
            "categories": request.env["it.ticket.category"].search([("active", "=", True)]),
            "teams": request.env["it.ticket.team"].search([("active", "=", True)]),
            "tags": request.env["it.ticket.tag"].search([]),
            "error_message": kwargs.get("error_message"),
        }
        return request.render("it_ticket_system.portal_ticket_form", values)

    @http.route("/it/tickets/create", type="http", auth="user", website=False, methods=["POST"])
    def create_ticket(self, **post):
        title = (post.get("name") or "").strip()
        if not title:
            return request.redirect("/it/tickets/new?error_message=Baslik+zorunludur")
        if not (post.get("category_id") or "").isdigit():
            return request.redirect("/it/tickets/new?error_message=Kategori+zorunludur")
        if not (post.get("description") or "").strip():
            return request.redirect("/it/tickets/new?error_message=Aciklama+zorunludur")

        vals = {
            "name": title,
            "description": post.get("description"),
            "severity": post.get("severity") or "medium",
            "priority": post.get("priority") or "0",
            "requester_id": request.env.user.id,
            "category_id": int(post["category_id"]),
        }
        if (post.get("team_id") or "").isdigit():
            vals["team_id"] = int(post["team_id"])
        tag_ids = [int(tag_id) for tag_id in request.httprequest.form.getlist("tag_ids") if str(tag_id).isdigit()]
        if tag_ids:
            vals["tag_ids"] = [(6, 0, tag_ids)]

        ticket = request.env["it.helpdesk.ticket"].create(vals)
        upload_errors = self._create_portal_attachments(ticket, request.httprequest.files.getlist("attachments"))
        if upload_errors:
            ticket.message_post(body="Ek dosya uyarilari: %s" % "; ".join(upload_errors), subtype_xmlid="mail.mt_note")
        return request.redirect(f"/it/tickets/{ticket.id}")

    @http.route("/it/tickets/<int:ticket_id>", type="http", auth="user", website=False)
    def ticket_detail(self, ticket_id, **kwargs):
        Ticket = request.env["it.helpdesk.ticket"]
        ticket = Ticket.browse(ticket_id).exists()
        if not ticket:
            return request.not_found()

        if not self._can_access_ticket(ticket_id):
            return request.redirect("/it/tickets")

        values = {
            **self._base_context(),
            "ticket": ticket,
            "allowed_actions": STATE_TRANSITIONS.get(ticket.state, set()),
            "messages": ticket.message_ids.filtered(
                lambda m: m.message_type in ("comment", "email") and (not m.subtype_id or not m.subtype_id.internal)
            ),
            "comment_error": kwargs.get("comment_error"),
        }
        return request.render("it_ticket_system.portal_ticket_detail", values)

    @http.route("/it/tickets/<int:ticket_id>/state", type="http", auth="user", website=False, methods=["POST"])
    def ticket_state_action(self, ticket_id, **post):
        action_key = (post.get("action") or "").strip()
        if action_key not in STATE_ACTIONS:
            return request.redirect(f"/it/tickets/{ticket_id}")

        Ticket = request.env["it.helpdesk.ticket"]
        ticket = Ticket.browse(ticket_id).exists()
        if not ticket:
            return request.redirect("/it/tickets")

        if not self._can_access_ticket(ticket_id):
            return request.redirect("/it/tickets")

        if action_key in STATE_TRANSITIONS.get(ticket.state, set()):
            getattr(ticket, STATE_ACTIONS[action_key])()
        return request.redirect(f"/it/tickets/{ticket_id}")

    @http.route("/it/tickets/<int:ticket_id>/comment", type="http", auth="user", website=False, methods=["POST"])
    def ticket_comment(self, ticket_id, **post):
        Ticket = request.env["it.helpdesk.ticket"]
        ticket = Ticket.browse(ticket_id).exists()
        if not ticket or not self._can_access_ticket(ticket_id):
            return request.redirect("/it/tickets")

        body = (post.get("comment") or "").strip()
        if not body:
            return request.redirect(f"/it/tickets/{ticket_id}?comment_error=Yorum+zorunludur")

        attachment_ids = []
        for uploaded in request.httprequest.files.getlist("attachments"):
            filename = (uploaded.filename or "").strip()
            if not filename:
                continue
            ext = os.path.splitext(filename)[1].lower()
            content = uploaded.read()
            if ext not in ALLOWED_ATTACHMENT_EXT or len(content) > MAX_ATTACHMENT_BYTES:
                continue
            attachment = request.env["ir.attachment"].sudo().create(
                {
                    "name": filename,
                    "datas": base64.b64encode(content),
                    "res_model": "it.helpdesk.ticket",
                    "res_id": ticket.id,
                    "type": "binary",
                    "mimetype": uploaded.mimetype,
                }
            )
            attachment_ids.append(attachment.id)
            ticket.sudo().write({"attachment_ids": [(4, attachment.id)]})

        ticket.message_post(body=body, subtype_xmlid="mail.mt_comment", attachment_ids=attachment_ids)
        return request.redirect(f"/it/tickets/{ticket_id}")

    @http.route("/it/teams", type="http", auth="user", website=False)
    def teams_page(self, **kwargs):
        if not self._is_admin():
            return request.redirect("/it")
        values = {**self._base_context(), "teams": request.env["it.ticket.team"].sudo().search([], order="sequence, name")}
        return request.render("it_ticket_system.portal_teams", values)

    @http.route("/it/categories", type="http", auth="user", website=False)
    def categories_page(self, **kwargs):
        if not self._is_admin():
            return request.redirect("/it")
        values = {**self._base_context(), "categories": request.env["it.ticket.category"].sudo().search([], order="sequence, name")}
        return request.render("it_ticket_system.portal_categories", values)

    @http.route("/it/tags", type="http", auth="user", website=False)
    def tags_page(self, **kwargs):
        if not self._is_admin():
            return request.redirect("/it")
        values = {**self._base_context(), "tags": request.env["it.ticket.tag"].sudo().search([], order="name")}
        return request.render("it_ticket_system.portal_tags", values)

    @http.route("/it/sla", type="http", auth="user", website=False)
    def sla_page(self, **kwargs):
        if not self._is_admin():
            return request.redirect("/it")
        values = {**self._base_context(), "slas": request.env["it.ticket.sla"].sudo().search([], order="sequence, name")}
        return request.render("it_ticket_system.portal_sla", values)

    @http.route("/it/users", type="http", auth="user", website=False)
    def users_page(self, **kwargs):
        if not self._is_admin():
            return request.redirect("/it")
        status = (kwargs.get("status") or "").strip()
        user_id = kwargs.get("user_id")
        status_message = ""
        status_kind = ""
        if status == "updated" and str(user_id).isdigit():
            updated_user = request.env["res.users"].sudo().browse(int(user_id))
            if updated_user.exists():
                status_message = f"Kullanici guncellendi: {updated_user.name}"
                status_kind = "ok"
        elif status == "error":
            status_message = "Kullanici guncellenemedi."
            status_kind = "danger"

        values = {
            **self._base_context(),
            "users": request.env["res.users"].sudo().search([("share", "=", False)], order="name"),
            "status_message": status_message,
            "status_kind": status_kind,
        }
        return request.render("it_ticket_system.portal_users", values)

    @http.route("/it/users/<int:user_id>/update", type="http", auth="user", website=False, methods=["POST"])
    def users_update(self, user_id, **post):
        if not self._is_admin():
            return request.redirect("/it")

        user = request.env["res.users"].sudo().browse(user_id).exists()
        if not user:
            return request.redirect("/it/users?status=error")

        try:
            is_it_support = post.get("is_it_support") == "1"
            it_available = post.get("it_available") == "1"
            user.write({"is_it_support": is_it_support, "it_available": it_available if is_it_support else False})
            return request.redirect(f"/it/users?status=updated&user_id={user.id}")
        except Exception:
            return request.redirect("/it/users?status=error")

    @http.route("/admin", type="http", auth="user", website=False)
    def legacy_admin(self, **kwargs):
        return request.redirect("/it")

    @http.route("/it-tickets", type="http", auth="user", website=False)
    def legacy_ticket_list(self, **kwargs):
        return request.redirect("/it/tickets")

    @http.route("/new-ticket", type="http", auth="user", website=False)
    def legacy_new_ticket(self, **kwargs):
        return request.redirect("/it/tickets/new")

    @http.route("/it-teams", type="http", auth="user", website=False)
    def legacy_teams(self, **kwargs):
        return request.redirect("/it/teams")

    @http.route("/it-categories", type="http", auth="user", website=False)
    def legacy_categories(self, **kwargs):
        return request.redirect("/it/categories")

    @http.route("/it-tags", type="http", auth="user", website=False)
    def legacy_tags(self, **kwargs):
        return request.redirect("/it/tags")

    @http.route("/it-sla", type="http", auth="user", website=False)
    def legacy_sla(self, **kwargs):
        return request.redirect("/it/sla")

    @http.route("/it-users", type="http", auth="user", website=False)
    def legacy_users(self, **kwargs):
        return request.redirect("/it/users")

    @http.route("/odoo/discuss", type="http", auth="public", website=False)
    def disable_discuss_root(self, **kwargs):
        if not request.session.uid:
            return request.redirect("/web/login?redirect=/it")
        return request.redirect("/it")

    @http.route("/odoo/discuss/<path:subpath>", type="http", auth="public", website=False)
    def disable_discuss_subpath(self, subpath=None, **kwargs):
        if not request.session.uid:
            return request.redirect("/web/login?redirect=/it")
        return request.redirect("/it")
