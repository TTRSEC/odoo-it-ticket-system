{
    "name": "IT Ticket System",
    "version": "18.0.5.0.0",
    "category": "Services/Helpdesk",
    "summary": "Complete IT helpdesk with SLA, teams, categories, priorities, and admin dashboard",
    "description": """
IT Ticket System
================
An internal IT helpdesk module featuring:

Core Features:

- Ticket categories (Hardware, Software, Network, etc.)
- Priority (stars) and severity levels
- Auto-incrementing ticket numbers (IT-00001)
- Tags for flexible classification

IT Teams:

- Team management with leaders and members
- Load-balanced auto-assignment (round-robin by workload)
- Team dashboard with stats

SLA Policies:

- Configurable SLA based on severity, priority, team, category
- Auto-calculated response and resolution deadlines
- SLA status tracking (On Track / At Risk / Failed)
- Default SLA policies included

Workflow:

- Kanban board with drag-and-drop
- Action buttons (Start, Wait, Resolve, Close, Cancel, Reopen)
- Deadline tracking with overdue alerts
- Time-to-respond and time-to-resolve metrics
- File attachments support

Communication:

- Email templates (created, assigned, resolved)
- Chatter integration with auto-subscribe

Security:

- Record-level rules (user/IT staff/admin)
- Internal notes visible only to IT staff

Admin:

- Dashboard at /it with live stats
- Quick action shortcuts
- Pivot and graph reporting views
    """,
    "depends": ["base", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/security_groups.xml",
        "security/ir_rule.xml",
        "data/ir_sequence_data.xml",
        "data/it_ticket_category_data.xml",
        "data/it_ticket_sla_data.xml",
        "data/ir_cron_data.xml",
        "data/mail_template_data.xml",
        "views/res_users_views.xml",
        "views/mail_cleanup_views.xml",
        "views/it_ticket_portal_templates.xml",
        "views/it_helpdesk_ticket_views.xml",
    ],
    "installable": True,
    "application": True,
    "license": "LGPL-3",
}
