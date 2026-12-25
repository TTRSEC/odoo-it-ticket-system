# IT Ticket System for Odoo 18

An internal IT helpdesk module for Odoo 18 Community with teams, SLA policies, routing rules and a web portal at `/it`. The interface is mostly Turkish.

## Features

- Tickets with categories, tags, priority, severity, attachments and automatic numbers (`IT-00001`).
- Assignment to the available team member with the fewest open tickets.
- SLA deadlines in business hours, with holidays and a pause while a ticket waits.
- A job every 5 minutes that alerts the team leader when an SLA is at risk or failed.
- Routing rules by category, location keyword and application keyword.
- Email templates for created, assigned and resolved tickets.
- Requesters see only their own tickets. Internal notes are limited to IT staff on the server side.

## Quick start

Docker with Compose is required.

```bash
cp .env.example .env     # then change POSTGRES_PASSWORD
docker compose run --rm odoo odoo -d it_ticket -i it_ticket_system --stop-after-init
docker compose up -d
```

Open <http://localhost:8069> and sign in with `admin` / `admin`. Change this password at once. The port is bound to `127.0.0.1` and the web database manager is off.

After a code change:

```bash
docker compose run --rm odoo odoo -d it_ticket -u it_ticket_system --stop-after-init
docker compose restart odoo
```

`docker compose down -v` stops the services and deletes all data.

## Tests

```bash
docker compose run --rm odoo odoo -d it_ticket -u it_ticket_system \
  --test-enable --test-tags /it_ticket_system --stop-after-init
```

The 7 tests cover access rules, internal notes, portal users, assignment and SLA alerts.

## Layout

| Path | Content |
|---|---|
| `custom_addons/it_ticket_system/models` | Tickets, teams, SLA, routing, holidays |
| `custom_addons/it_ticket_system/controllers` | Portal pages under `/it` |
| `custom_addons/it_ticket_system/security` | Groups, access rights, record rules |

## License

LGPL-3.0
