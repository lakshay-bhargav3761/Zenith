# Zenith HTTP API

All endpoints live under `/api/v1` (health checks under `/api`). This page is generated from the FastAPI app;
the interactive schema is served at `/api/docs` and the raw OpenAPI document at `/api/openapi.json`.

## Conventions

- **Auth:** an HTTP-only session cookie set by `POST /api/v1/auth/login`. There are no bearer tokens.
- **CSRF:** every state-changing request must send `X-Zenith-Client: web` (a custom header browsers cannot add cross-site without a CORS preflight); requests without it get 403.
- **Errors:** `{"detail": "human readable message"}` with a 4xx/5xx status; validation errors return 422 with field details.
- **Rate limits:** auth endpoints and the API as a whole are rate limited per IP (see `AUTH_RATE_LIMIT`, `API_RATE_LIMIT`); 429 when exceeded.
- **Ownership:** every resource, session, plan and attempt is scoped to the signed-in user; other users' IDs return 404.
- **Dates:** timestamps are UTC ISO-8601; calendar days (`date` fields, `?day=`) use `APP_TIMEZONE`.


## account

| Method | Path | Summary |
|---|---|---|
| `DELETE` | `/api/v1/account` | Delete Account |
| `GET` | `/api/v1/account/export` | Export Data |
| `GET` | `/api/v1/exam-config` | Exam Config |
| `POST` | `/api/v1/onboarding` | Complete Onboarding |
| `GET` | `/api/v1/profile` | Get Profile |
| `PATCH` | `/api/v1/profile` | Update Profile |
| `DELETE` | `/api/v1/profile/avatar` | Delete Avatar |
| `GET` | `/api/v1/profile/avatar` | Get Avatar |
| `POST` | `/api/v1/profile/avatar` | Upload Avatar |
| `PATCH` | `/api/v1/settings/preferences` | Update Preferences |
| `GET` | `/api/v1/taxonomy` | Get Taxonomy |

## auth

| Method | Path | Summary |
|---|---|---|
| `POST` | `/api/v1/auth/change-email` | Change Email |
| `POST` | `/api/v1/auth/change-password` | Change Password |
| `POST` | `/api/v1/auth/confirm-email-change` | Confirm Email Change |
| `POST` | `/api/v1/auth/forgot-password` | Forgot Password |
| `POST` | `/api/v1/auth/login` | Login |
| `POST` | `/api/v1/auth/logout` | Logout |
| `GET` | `/api/v1/auth/me` | Me |
| `POST` | `/api/v1/auth/register` | Register |
| `POST` | `/api/v1/auth/resend-verification` | Resend Verification |
| `POST` | `/api/v1/auth/reset-password` | Reset Password |
| `GET` | `/api/v1/auth/sessions` | List Sessions |
| `POST` | `/api/v1/auth/sessions/revoke-others` | Revoke Others |
| `DELETE` | `/api/v1/auth/sessions/{session_id}` | Revoke Session |
| `POST` | `/api/v1/auth/verify-email` | Verify Email |

## health

| Method | Path | Summary |
|---|---|---|
| `GET` | `/api/health` | Health |
| `GET` | `/api/health/ready` | Ready |
| `GET` | `/api/v1/config/public` | Public Config |

## insights

| Method | Path | Summary |
|---|---|---|
| `GET` | `/api/v1/activity` | Activity |
| `GET` | `/api/v1/activity/attempts` | Attempt History |
| `GET` | `/api/v1/analytics` | Get Analytics |
| `GET` | `/api/v1/analytics/export` | Export |
| `GET` | `/api/v1/dashboard` | Dashboard |
| `GET` | `/api/v1/ml/models` | Ml Models |
| `GET` | `/api/v1/syllabus` | Syllabus |
| `PUT` | `/api/v1/syllabus/{topic_code}/status` | Set Status |
| `GET` | `/api/v1/weak-areas` | Weak Areas |
| `GET` | `/api/v1/weak-areas/{topic_code}` | Weak Topic |

## planning

| Method | Path | Summary |
|---|---|---|
| `GET` | `/api/v1/daily-plan` | Get Plan |
| `GET` | `/api/v1/daily-plan/calendar` | Plan Calendar |
| `GET` | `/api/v1/daily-plan/history` | Plan History |
| `POST` | `/api/v1/daily-plan/recommendations` | Recommendations |
| `POST` | `/api/v1/daily-plan/recommendations/approve` | Approve |
| `POST` | `/api/v1/daily-plan/tasks` | Create Task |
| `DELETE` | `/api/v1/daily-plan/tasks/{tid}` | Delete Task |
| `PATCH` | `/api/v1/daily-plan/tasks/{tid}` | Update Task |
| `GET` | `/api/v1/revisions` | List Revisions |
| `POST` | `/api/v1/revisions` | Create Revision |
| `GET` | `/api/v1/revisions/calendar` | Revisions Calendar |
| `POST` | `/api/v1/revisions/from-recommendations` | Revisions From Weak |
| `GET` | `/api/v1/revisions/history` | Revision History |
| `DELETE` | `/api/v1/revisions/{rid}` | Delete Revision |
| `PATCH` | `/api/v1/revisions/{rid}` | Update Revision |
| `POST` | `/api/v1/revisions/{rid}/complete` | Complete Revision |

## practice

| Method | Path | Summary |
|---|---|---|
| `GET` | `/api/v1/practice/bookmarks` | List Bookmarks |
| `POST` | `/api/v1/practice/bookmarks` | Set Bookmark |
| `POST` | `/api/v1/practice/generate` | Generate Practice |
| `GET` | `/api/v1/practice/sessions` | List Sessions |
| `GET` | `/api/v1/practice/sessions/{sid}` | Get Session |
| `POST` | `/api/v1/practice/sessions/{sid}/progress` | Save Progress |
| `PUT` | `/api/v1/practice/sessions/{sid}/questions/{qid}/response` | Save Response |
| `POST` | `/api/v1/practice/sessions/{sid}/retry-incorrect` | Retry Incorrect |
| `POST` | `/api/v1/practice/sessions/{sid}/similar` | Generate Similar |
| `POST` | `/api/v1/practice/sessions/{sid}/start` | Start Session |
| `POST` | `/api/v1/practice/sessions/{sid}/submit` | Submit Session |

## pyq

| Method | Path | Summary |
|---|---|---|
| `GET` | `/api/v1/pyq/questions` | Questions |
| `POST` | `/api/v1/pyq/questions/{qid}/attempt` | Attempt |
| `PUT` | `/api/v1/pyq/questions/{qid}/mark` | Mark |
| `GET` | `/api/v1/pyq/years` | Years |

## resources

| Method | Path | Summary |
|---|---|---|
| `GET` | `/api/v1/resources` | List Resources |
| `GET` | `/api/v1/resources/folders` | List Folders |
| `POST` | `/api/v1/resources/folders` | Create Folder |
| `DELETE` | `/api/v1/resources/folders/{folder_id}` | Delete Folder |
| `PATCH` | `/api/v1/resources/folders/{folder_id}` | Rename Folder |
| `GET` | `/api/v1/resources/storage` | Storage Info |
| `POST` | `/api/v1/resources/uploads` | Init Upload |
| `DELETE` | `/api/v1/resources/uploads/{upload_id}` | Abort Upload |
| `GET` | `/api/v1/resources/uploads/{upload_id}` | Upload Status |
| `POST` | `/api/v1/resources/uploads/{upload_id}/complete` | Complete Upload |
| `PUT` | `/api/v1/resources/uploads/{upload_id}/parts/{part}` | Upload Part |
| `DELETE` | `/api/v1/resources/{resource_id}` | Delete Resource |
| `GET` | `/api/v1/resources/{resource_id}` | Get Resource |
| `PATCH` | `/api/v1/resources/{resource_id}` | Update Resource |
| `GET` | `/api/v1/resources/{resource_id}/chunks` | Get Chunks |
| `GET` | `/api/v1/resources/{resource_id}/pages/{page_number}` | Get Page Text |
| `POST` | `/api/v1/resources/{resource_id}/reprocess` | Reprocess |
| `GET` | `/api/v1/resources/{resource_id}/url` | Resource Url |

