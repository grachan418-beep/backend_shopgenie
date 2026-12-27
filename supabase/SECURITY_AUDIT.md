# ShopGenie Data API security review

## Findings on 11 December 2026

Live PostgreSQL 17.11 was inspected in read-only transactions. The audit queried
catalog metadata and migration history. It did not read customer or business rows.

| Severity | Finding | Scope |
| --- | --- | --- |
| Critical | RLS disabled and effective SELECT, INSERT, UPDATE and DELETE for both client roles | 24 public tables, including users, profiles, email challenges, sessions, auth/group relations, invoices, inventory, audit logs, shops and products |
| Critical | Sensitive data and authorization fields share exposed tables | User password hashes, worker-code hashes, account verification and privilege fields, profile contact fields, Django session data, challenge hashes and product cost prices |
| High | Sequence and future-object grants | 20 existing sequences granted to client roles, plus public default grants for both the application creator and Supabase's managed creator |
| Medium | Django uses an RLS-bypassing PostgreSQL login | Application authorization runs in Django. A dedicated runtime/migration role split is a separate change requiring credential and permission coordination |
| Medium | The AI repository tracks an environment file | The current file showed no populated values matching the sensitive variable checks. Historical values and credential validity were not verified. Use ignored local config or secret injection for future credentials |

The other eight public tables were the customer activity and presentation tables.
Their RLS was enabled and client grants had already been removed. The
service_role retained access to all 32 public tables. No public views,
materialized views, foreign tables, functions or RPC definitions were present.
The inventory also found Supabase-managed objects outside public; they are
untouched. Confirm the configured exposed schemas and enabled Data API
integrations in the dashboard. SQL connection settings did not reveal the
PostgREST exposed-schema list.

No modern Supabase secret-key patterns or legacy service-role JWTs were detected
in the scanned current application source. That pattern scan cannot rule out
other credential formats, older revisions, or externally distributed bundles.

## Change

The SQL migration enables RLS over all 32 reviewed tables, removes table,
column and sequence grants from PUBLIC, anon, authenticated and service_role,
and removes schema-local default grants for the reviewed object creators.
It preserves Django's privileges, does not change the Auth or Storage schemas,
and adds SELECT-only policies for the existing AI catalog role on its three
already granted tables. Browser apps use Django for catalog and business data
and Supabase Auth for OAuth and identity. Django remains responsible for
publication, customer isolation, shop scoping, and admin authorization.

Migration guards abort the transaction if schema, ownership, policy shape or
effective inherited grants are unexpected. It handles both the live
email-verification table name and the renamed table present in current Django
migrations. The migration includes no grants to API roles, data statements,
table drops, or role changes.

## Deployment after explicit approval

1. Confirm the project by comparing the backend connection and dashboard project
   privately. Review **Integrations → Data API** and its exposed schemas. Confirm
   no external integration uses public PostgREST tables, including service-role
   jobs. Save a secure recovery point and a private schema-only dump that
   includes ownership, ACLs, default ACLs, RLS state and policies. Verify that a
   disposable restore works. Run audit_shopgenie_data_api.sql and retain the
   metadata output with the recovery point.
2. Apply only 20261211000000_harden_shopgenie_data_api.sql using the tested
   database owner connection and psql with -X -v ON_ERROR_STOP=1 -f. Use a
   securely configured connection profile. Review any error before attempting
   a second run. Use the existing or approved migration tracking process to
   record the applied version.
3. Re-run the audit. Confirm all 32 tables have RLS, no effective public or API
   role object grants remain, and the three AI policies are present. Validate
   private operations with isolated test identities and fixture data in
   staging. Check real deployment health using Django's public catalog, admin
   and authorized shop paths, and AI's read-only catalog path. Do not use or
   modify unrelated customer records for verification.
4. Open **Advisors → Security Advisor** in the confirmed Supabase project and
   re-run checks. Review RLS Disabled in Public and Sensitive Columns Exposed.
   RLS Enabled No Policy notices can remain for Django-only tables by design.
   Keep the advisor enabled. Review Supabase's automatically exposed new tables
   setting separately. The managed supabase_admin defaults cannot be changed
   by the current application owner and are outside this migration. Require
   explicit RLS and ACL checks on each new application table or routine.

Sources: [Supabase API security](https://supabase.com/docs/guides/api/securing-your-api)
and [Supabase Security Advisor](https://supabase.com/docs/guides/observability/advisors).

## Rollback instructions

The transaction rolls itself back on error. After a successful commit, prefer
repairing the affected Django or AI integration while keeping client access
closed. If an explicit rollback is approved, prepare a transactional inverse
against the captured schema ACL and RLS state. Remove the three added AI
policies, restore only reviewed prior privileges or defaults required for the
affected integration, and restore individual prior RLS flags only on those
objects if necessary. Rehearse the inverse on the disposable restore before
using it. A full ACL/RLS reversal would reopen the exposure and needs explicit
approval. Do not load the full recovery dump into the live database.

## Isolated evidence

- PostgreSQL 18 with Supabase-style role grants: migration committed twice,
  accepted both reviewed challenge-table names, and aborted when anon inherited
  the AI catalog grant. The security test denied 27 direct SQL operations across
  the three API roles, checked Django write/read/update/delete on synthetic
  data, verified unexposed defaults for new tables and sequences, and
  confirmed read-only AI catalog access.
- Django: all 262 existing tests passed on disposable PostgreSQL using
  manage.py test --noinput --verbosity 1. In addition, 28 focused authorization tests passed against a migrated,
  hardened PostgreSQL test database, including cross-customer and cross-shop
  isolation, published catalog browsing and the admin access matrix.
- AI: 4 health and admin-endpoint tests passed. These did not run live inference.
- Vite and both Flutter web release builds succeeded. Flutter full suites
  reported Customer 112 passed / 4 failed and Owner 37 passed / 4 failed.
  Flutter analyze reported issues in both applications. No app source was
  edited in this audit.

## Exposure follow-up

The review confirmed an unsafe permission configuration. It did not determine
whether anyone used it. Preserve and inspect available Supabase API and
database logs for unexpected access or changes to high-risk objects. Any
credential rotation or live incident response action should be reviewed
separately.

## Production rollout checkpoint, 11 December 2026

The configured database targets Supabase project aneyburinqdegcbrllbc, database
postgres, PostgreSQL 17.11. A fresh read-only check found 32 public tables,
eight with RLS and 24 without. Both client roles have effective SELECT,
INSERT, UPDATE and DELETE on those 24 tables. service_role has those
permissions on all 32 tables. The read-only AI role can read three tables
and write none. The sequence recheck found API privileges on 21 sequences for
each client role and 29 for service_role. These counts supersede the initial
sequence inventory in this report.

The dashboard redirected to sign-in. PostgreSQL showed no exposed-schema
override in its role/database settings. This does not inventory managed
gateway settings, Edge Functions, third-party clients or historical log
retention. The checked Owner, Customer, React, Django and AI sources do not
call direct PostgREST or GraphQL data endpoints. Confirm exposed schemas,
external service-role jobs and any direct consumers in the signed-in
dashboard before a production change.

### Recovery rehearsal

The private local security-rollout-20261211T170757Z recovery directory contains
a schema-only archive with all 32 tables and 68 ACL entries, and a public
recovery archive with all 32 table-data sections and 68 ACL entries. Both
archive catalogs and complete payloads passed pg_restore validation. The
schema-only archive restored to disposable PostgreSQL using test role names,
with the default public schema creation entry omitted because initdb already
created it. Before migration the restore reported 32 tables and eight with
RLS. After migration it reported 32 tables with RLS and zero effective table
or column access pairs for the three API roles. No production row data was
restored. The full public recovery archive does not cover Supabase Auth or
Storage data.

### Historical incident evidence

PostgreSQL currently logs DDL. Connection logging and pgAudit are off. The
database Auth audit table had zero rows. Visible statement statistics reported
seven cumulative anon calls and 334 authenticator calls. Those aggregates
lack per-request identity and results and do not establish data access or
tampering. Gateway, Auth and PostgreSQL event-level logs and Security Advisor
are still dashboard-gated. Preserve any retained evidence in a private
location. Review REST and GraphQL requests and outcomes for affected objects,
Auth account changes and PostgreSQL DDL or privilege changes. Do not export
customer rows or log payloads to the repository.

Historical access remains undetermined. Avoid blanket resets solely on the
basis of counters. If logs show access to sessions, account credentials,
worker codes or verification challenges, scope the corresponding invalidation
or rotation to the affected data and request explicit approval. If retention
cannot settle the question, review precautionary action separately based
on the duration and scope of exposure.

### Containment and release gate

After confirming no direct consumer, disabling the Data API can close the
HTTP exposure quickly. That is a separate production setting and needs
approval. Apply the SQL migration even if the Data API is disabled so the
database privileges remain restrictive. Re-run the metadata audit, verify
safe REST denials or gateway shutdown, smoke-test Django and the dedicated AI
role, then re-run Security Advisor. Unexpected exposure or dependency findings
stop deployment. Keep the Data API closed if an integration needs repair and
avoid a blanket privilege rollback.

No existing CI workflow was found in the repository. The locally added
tests/assert_shopgenie_data_api_security.sql is a read-only gate for a future
CI job to run with psql -X -v ON_ERROR_STOP=1 -f on a disposable PostgreSQL
database after migrating. It checks RLS, effective relation/column/sequence
grants, public routine access and unsafe application default ACLs.
Supabase-managed default ACLs are reported separately. Run
tests/verify_shopgenie_data_api.sql on the disposable fixture for role
regressions.

### Local regression rerun

Customer: 137 Flutter tests passed. Analyzer: 0 errors, 5 warnings and 38
informational diagnostics. Owner: 41 Flutter tests passed. Analyzer: 0
errors, 1 warning and 33 informational diagnostics. The prior failures
were stale test fixtures, incompatible mocks, old UI labels, or a
secondary compiler failure. Repairs were limited to test files. The
Owner and Customer web builds and React/Vite build succeeded. All six AI
scan endpoint tests passed using isolated fixtures. No live authentication
or inference workflow was exercised for this production checkpoint.

The SQL regression gate passed on the hardened schema and rejected each
deliberate regression tested: missing RLS, a direct anonymous table
grant, and an unsafe future table default grant.

Django was rerun for this checkpoint against a disposable PostgreSQL database.
All 262 tests passed in 730.240 seconds and Django reported zero system-check
issues. The disposable PostgreSQL process was stopped.

## Production deployment result

Only 20261211000000_harden_shopgenie_data_api.sql was committed to project
aneyburinqdegcbrllbc. The immediate audit and SQL regression gate both passed.
Public tables with RLS changed from 8 of 32 to 32 of 32. For anon and
authenticated, effective readable and writable public tables went from 24 to 0
and sequences with grants from 21 to 0. For service_role those counts went from
32 to 0 and 29 to 0 respectively. The AI role retained three SELECT policies
and three readable catalog tables with no write or sequence access. Managed
supabase_admin defaults remain and must be monitored.

Before deployment, the signed-in dashboard showed the project's main branch,
an enabled Data API with public and graphql_public exposed, 24 of 32 exposed
tables, and Data API and Vault as the two installed integrations. No Edge
Functions were deployed. The retained 24-hour gateway filters found no REST or
GraphQL events, and the PostgREST error view returned no results. Auth and
PostgreSQL logs had entries but did not establish unauthorized activity. This
limited window does not rule out historical access or intermittent external jobs.

The full public recovery archive passed checksum verification and restored
successfully to a private, password-protected loopback instance. The restored
database contained 32 tables and 37 validated foreign keys. The cluster was
stopped and the operating-system ACL-protected archive remains available. No
individual records were read or printed during rehearsal.

After deployment, the Data API settings showed 0 of 32 exposed public tables.
Advisor Center showed no critical issues. All 24 RLS Disabled in Public and
both Sensitive Columns Exposed findings cleared. It still reports 29 RLS
Enabled No Policy notices for Django-only tables, an Auth leaked-password
protection warning, and performance findings. No dashboard setting was edited.

The existing publishable key received HTTP 200 from Supabase Auth settings.
Zero-row REST GETs for users, products, sessions and saved locations returned
HTTP 401 and PostgreSQL 42501. No live write probes, synthetic accounts, or
authenticated/service-role HTTP probes were performed. Effective SQL grants
for all three roles were verified separately.

Django public product and shop handlers returned 200 against read-only
production PostgreSQL in an in-process request smoke test. Anonymous
Customer and Admin endpoints returned 401. The local port 8000 listener was
unavailable during the smoke test, so authenticated browser workflows
are not verified. Owner, Customer, website and Admin shells returned 200.
AI health returned 200 in PostgreSQL mode with YOLO and OpenCLIP loaded,
OCR unavailable and zero FAISS vectors. PostgreSQL's cumulative calls for
the AI role increased from 2435 to 2441 after deployment. This was not a live
recognition test.

All six Flutter analyzer warnings were removed locally: two unreachable
switch defaults, three unused Customer test imports, and one unused Owner
widget import. Both analyzers now report zero errors and zero warnings,
with 38 Customer and 33 Owner informational diagnostics. Flutter suites
passed, Customer 137 and Owner 41. These source changes were not deployed.
