# Service-Now (CRM)

Automates the creation and lifecycle management of Customer Service Requests linked to AWS orders. The extension creates a ticket when an order enters a specific phase, adds comments as the order progresses, and reads the ticket status to decide the next step.

The migration sync job also creates a ticket outside the order flow: once the billing transfer of a migrated account is effective, it notifies the MCoE team that the transfer is active (template `BILLING_TRANSFER_START_TEMPLATE`, correlated with the migration order id). The ticket id is stored in the `crmMigrationTicketId` fulfillment parameter of the agreement, which the job checks before creating the ticket so a retried row never gets a second one; the migrated-customer ticket created during fulfillment uses `crmOnboardTicketId` instead. The row already shows `Upgrading services` when the job creates the ticket. A row whose ticket fails stays in `Upgrading services` with the error detail and is retried on the next daily run. When the ticket is created but its id cannot be stored in the agreement, the row also stays in `Upgrading services`, the services upgrade is not started in that run, and the error keeps the ticket id so an operator can store it in `crmMigrationTicketId` before the next run, which would otherwise create a second ticket.

The daily agreement sync creates the customer roles ticket for the MCoE team (template `ROLES_REMOVED_TEMPLATE`, correlated with the agreement id) when the roles of an agreement are removed, or when a PLES (`PartnerLedSupport`) customer has never deployed them. The ticket id is stored in the `crmRolesSyncTicketId` fulfillment parameter of the agreement, separate from the `crmCustomerRoleTicketId` ticket of the order flow. Before creating a ticket for removed roles, the job reads the stored ticket and only creates a new one when it is `Resolved`. When the stored ticket cannot be read, the error is logged and `customerRolesDeployed` is not updated, so the next daily run checks again. A PLES customer who has never deployed the roles only gets a ticket when none is stored. When the ticket cannot be created, `customerRolesDeployed` is not updated, so the next daily run tries again. When the ticket is created but its id cannot be stored, the email is not sent and the Teams error keeps the ticket id so an operator can store it in `crmRolesSyncTicketId` before the next run, which would otherwise create a second ticket. In dry run no ticket is created.

Termination orders create two tickets:

- The COB termination ticket (template `ORDER_TERMINATION_TEMPLATE`) after the extension schedules the end of the billing transfer. It states the termination scenario, whether this order requested the withdrawal, the agreement and the billing transfer end date. Its id is stored in `crmTerminateOrderTicketId`, which the agreement sync also uses. The order saves the id as soon as ServiceNow returns it, before it moves to the next phase. The order does not create a second ticket when the parameter already holds one. When the ticket ID cannot be stored, the error log and the Teams notification keep the ticket ID, so an operator can store it in `crmTerminateOrderTicketId` before the next run, which would otherwise create a second ticket. When ServiceNow returns no ticket ID, the order stops with a Teams notification and tries again on the next run. The title, the service type and the sub service are configurable, see [Configuration](#configuration).
- The commitment removal ticket for the MCoE team (template `COMMITMENT_REMOVAL_TEMPLATE`) when the customer has an active fixed commitment handshake. Its id is stored in `crmCommitmentTicketId` as soon as ServiceNow returns it, and the order checks it before it creates the ticket. The order waits until the commitment is no longer active, then schedules the end of the billing transfer. An order without the `crmCommitmentTicketId` parameter stops before it creates the ticket, because it cannot store the id. When ServiceNow returns no ticket ID, the order stops with a Teams notification. When the ticket ID cannot be stored, the error log and the Teams notification keep the ticket ID, so an operator can store it in `crmCommitmentTicketId` before the next run, which would otherwise create a second ticket.

## Authentication

OAuth 2.0 Client Credentials. Every request carries a `Bearer` token, an `x-api-version` header, and an `x-correlation-id` header set to the MPT order ID.

```http
POST <EXT_CRM_OAUTH_URL>
Content-Type: application/x-www-form-urlencoded

client_id=<EXT_CRM_CLIENT_ID>
client_secret=<EXT_CRM_CLIENT_SECRET>
grant_type=client_credentials
audience=<EXT_CRM_AUDIENCE>
```

The `OAuthSessionClient` base class in [`swo_aws_extension/swo/base_client.py`](../../swo_aws_extension/swo/base_client.py) refreshes the token transparently. The CRM client additionally injects `x-api-version: 3.0.0` on every request.

## Configuration

| Environment Variable | Description |
| --- | --- |
| `EXT_CRM_API_BASE_URL` | Base URL for the Service-Now API |
| `EXT_CRM_OAUTH_URL` | OAuth token endpoint |
| `EXT_CRM_CLIENT_ID` | OAuth client ID |
| `EXT_CRM_CLIENT_SECRET` | OAuth client secret |
| `EXT_CRM_AUDIENCE` | Token audience parameter |
| `EXT_CRM_COB_TICKET_TITLE` | Optional title of the COB termination ticket. Default: `AWS - Action Required : Agreement Termination` |
| `EXT_CRM_COB_SERVICE_TYPE` | Optional service type of the COB termination ticket. Default: the service type of the other tickets |
| `EXT_CRM_COB_SUB_SERVICE` | Optional sub service of the COB termination ticket. Default: the sub service of the other tickets |

## Operations

| Operation | Method | Endpoint | Description |
| --- | --- | --- | --- |
| Create Service Request | `POST` | `/ticketing/ServiceRequests` | Creates a new ticket; returns `{"id": "CS0004728"}` |
| Get Service Request | `GET` | `/ticketing/ServiceRequests/{id}` | Returns service request details |
| Add Comment | `POST` | `/ticketing/ServiceRequests/{id}/comments` | Appends a comment with `{"value": "..."}` |

All operations send `Authorization: Bearer <token>`, `x-api-version: 3.0.0`, and `x-correlation-id: <mpt_order_id>`.

## Code Reference

Client: [`swo_aws_extension/swo/crm_service/client.py`](../../swo_aws_extension/swo/crm_service/client.py)
