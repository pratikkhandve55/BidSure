# BidSure REST API

The API base path is `/api/v1`. Requests use JSON apart from multipart uploads. Reports and authorized evidence downloads return binary files. The running service exposes its [interactive reference](http://127.0.0.1:8000/api/docs) and [OpenAPI schema](http://127.0.0.1:8000/api/openapi.json).

## Authentication

Post `email` and `password` to `/auth/login`. The response contains a public profile, an access token and a refresh token. Send `Authorization: Bearer <access_token>` on protected requests. Access tokens expire after 25 minutes. Refresh tokens last seven days and rotate on use. Password resets revoke outstanding sessions. A disabled account loses API access.

## Resource operations

| Resource | Operations |
| --- | --- |
| Health and workspace | `GET /health` returns database readiness, dataset mode and registry availability. `GET /workspace` returns the dashboard and records visible to the current role. |
| Identity | `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/forgot`, `/auth/reset`. Demo mode also exposes `POST /auth/demo/{role}`. |
| Accounts | `GET /users`, `PUT /users/{id}`, `PUT /users/me/profile`, `GET /organizations`, `PUT /organizations/{id}`. User administration requires the administrator role. |
| Tenders | `GET` and `POST /tenders`. `GET`, `PUT` and `DELETE /tenders/{id}`. `POST /tenders/{id}/status/{action}` accepts publish, close or archive for an allowed transition. |
| Requirements | Include requirements in the tender create/update payload. `GET /requirements` and `GET /tenders/{id}` expose configuration. Publication locks the terms. |
| Bids | `POST /bids` takes a tender ID and creates or returns the organization's draft. `PUT /bids/{id}` saves its declaration. `POST /bids/{id}/submit` returns the timestamped acknowledgement. `GET /bids/{id}` includes evidence, findings, risk and permitted decision history. |
| Documents | `POST /documents` takes multipart fields `file`, `category` and either `bid_id` or `tender_id`. Replacing evidence preserves the earlier version. `GET /documents/{id}` returns fields, page text and jobs. |
| Private files | `GET /documents/{id}/file` streams an authorized download. Add `?inline=true` for preview. |
| Document intelligence | `GET /classification` and `GET /ocr` list results. `POST /documents/{id}/retry` and `/cancel` control eligible jobs. Officers use `PUT /documents/{id}/correction` with a category, corrected values and reason. |
| Compliance | `GET /compliance` lists scoped findings. `POST /compliance/{finding_id}/review` records an officer's finding and justification. |
| Verification and risk | `GET /verification` returns source configuration. `GET /risk` returns bid-level risk with supporting indicators. External checks record the source, outcome, reference and timestamp. |
| Suppliers and decisions | `GET /suppliers/{tender_id}` ranks participating suppliers. `POST /bids/{id}/decisions` takes an action, remarks and optional evidence. `GET /decisions` requires staff access. |
| Reports | `POST /reports` accepts `kind`, `scope_id` and `fmt`. Use a bid ID for bid reports, a tender ID for tender evaluation/comparison and empty scope for audit. `GET /reports/{id}/file` downloads the owner's export. |
| Notifications | `GET /notifications` and `POST /notifications/{id}/read`. Use `all` to mark the current user's notifications as read. |
| Administration | `PUT /admin/settings/{name}` updates categories, sources, risk weights or supplier weights. `PUT /admin/policy`, `POST /admin/announcements` and demo-only `POST /admin/reset-demo` manage workspace operations. |
| Audit | `GET /audit` supports search, sorting and paging across the complete staff audit history. Events expose actor, entity, ID, timestamp and change metadata. |

Collections accept `q`, `status`, `sort`, `descending`, `offset` and `limit` where applicable. Paginated responses contain `total`, `items`, `offset` and `limit`. Default page size is 25 and the maximum is 250. Account directories and within-tender comparisons return arrays.

## Evidence and evaluation

Each finding links a bid, a tender requirement and the supporting document when available. Evidence records its expected values, extracted fields, rule and evaluation date. Each extracted field has its source, supporting text, page and available OCR confidence. PDF text extraction carries no OCR confidence. Documents retain job history and previous-version references.

Expiry is checked against the tender deadline. Sector and effective date determine applicability. Mandatory findings govern the compliance result. Optional scoring and risk points are calculated separately. Officer reviews require remarks. A final decision locks the submission.

## Authorized provider integration

Install a trusted module implementing the `Provider` protocol in `backend/app/providers.py`. Set its import path in `BIDSURE_REGISTRY_ADAPTER` in live mode and configure the provider's actual authorization. Editing a source directory label only changes its display name.

An adapter declares supported categories and implements `verify(category, identifier)`. A `RegistryReply` supplies a disposition, source name, response reference and explanation. Confirmed and mismatched results require both a source and a reference. The HTTPS helper bounds connection and read timeouts and retries transient read failures once. Disconnected providers, transport failures and incomplete responses yield unavailable evidence. No provider credentials are included.

## Errors

Invalid input returns HTTP 422 with field locations. Missing or expired sessions return 401. Role restrictions return 403. Other vendors' private records return 404. Conflicting transitions and duplicate submissions return 409. Oversized, unsupported and corrupt documents return 413, 415 or 422. Errors use the `detail` field.
