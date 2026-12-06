# DeskForecast User Manual

DeskForecast lets requesters submit help desk tickets and lets IT staff review, categorize, and assign them. The classifier suggests a category based on the ticket description. Staff can review uncertain predictions and route those tickets manually.

[Open the hosted DeskForecast app](https://deskforecastumgc.pythonanywhere.com/)

## Requester

1. Select **Create account** and enter your name, email, and password. DeskForecast signs you in automatically after you create your account.
2. Select **Submit a ticket**. Enter a short title and describe what happened. Include the affected application or device, what you were trying to do, and any error message you saw. Leave passwords and other private information out of the ticket.
3. Submit the ticket and open **My tickets** to check its status. This page shows the tickets submitted under your account.

### Example ticket

**Title:** SharePoint documents won’t load

**Description:** I can open our SharePoint site, but the files in our shared document library won’t load.

## Technician

1. Sign in with your staff account and open **Ticket queue**.
2. Select a ticket’s title to open it. Review the description, predicted category, and current status.
3. Under **Assign ticket**, choose your name and select **Save assignment**. Return to the queue and confirm the ticket shows you as the assignee.

## Manager

1. Sign in with your manager account and open **Ticket queue**.
2. To find tickets that need review, set **Filter by status** to `needs_review`.
3. Select a ticket’s title to open it. Under **Assign ticket**, choose the technician who should handle it and select **Save assignment**.
4. Return to the queue and confirm the technician appears as the assignee. Use the queue to see which tickets have an assignee and which are still unassigned.

## Ticket statuses

| Status | What it means |
| --- | --- |
| `open` | The ticket has been classified and is waiting for staff to pick it up. |
| `needs_review` | The ticket needs staff review, for example because the classifier was uncertain. |
| `needs_info` | The description needs more detail before the issue can be classified. Submit a new ticket with more detail. Tickets can’t be edited after submission. |
| `assigned` | A staff member has been assigned to the ticket. |
| `closed` | The ticket has been marked resolved. |

## Staff accounts

An administrator creates technician and manager accounts from the DeskForecast project folder using the command below. The website’s **Create account** page creates requester accounts.

```bash
flask --app app create-user
```

See the [deployment guide](deployment.md) for setup instructions.
