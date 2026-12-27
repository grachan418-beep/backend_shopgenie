# ShopGenie readiness checkpoint — 12 December 2026

Production hardening remains in place. The read-only SQL gate passed against
the confirmed Supabase project. The preceding live dashboard check showed
zero exposed reviewed tables and zero critical findings. The 29 no-policy
notices describe Django-only tables. They should retain deny-by-default RLS.
The dedicated AI login has SELECT-only catalog access. The managed
supabase_admin default grants remain outside the migration.

## Local changes

- Restored the Django loopback listener on port 8000. The previous listener
  was absent and its exit cause was not recorded. This launch injects the
  verified Supabase Auth URL and the same existing internal key as AI into
  Django's process environment. Persist those settings through a protected
  launch profile or managed secret at the next approved deployment.
- The SQLite LAN launcher now clears DATABASE_URL inside Python before
  Django loads dotenv. It also provisions the throttle-cache table after
  SQLite migrations. This prevents the local SQLite option from inadvertently
  inheriting the production connection and fixes fresh local login HTTP 500s.
- In the React Admin console, loading now refers to restoring a session.
  The login form owns its submission state, so a denied login retains and
  shows its error message. A browser fixture verified customer denial,
  developer sign-in, dashboard access, reload and logout.
- AI index tests now create their own synthetic catalog and explicit artifact
  paths. Existing assertions and the production index guard remain in force.
- Added .github/workflows/django-security.yml for Django and SQL security
  regression tests using disposable PostgreSQL and fixture-only credentials.
  GitHub execution is pending. No production connection is configured.

## Verification

| Component | Status | Evidence and limits |
| --- | --- | --- |
| Reviewed database security | PASS | Read-only production SQL regression gate and preceding live REST and Advisor checks |
| Django API | PASS | Restored localhost listener, live PostgreSQL catalog and guest browser search requests. 262 tests passed on disposable SQLite |
| Customer authenticated browser workflows | NOT VERIFIED | Guest search passed with a synthetic no-match query. 137 Flutter tests passed. Google callback, profile writes, and account lifecycle still need a controlled authenticated browser fixture |
| Owner and worker browser workflows | NOT VERIFIED | Existing authenticated Owner requests for profile and dashboard returned 200. 41 Flutter tests passed. Synthetic Owner and Worker sign-in, billing, registration and OTP were not run end to end in Chrome |
| React website | PASS | HTTP shell and Vite build passed. Informational site navigation was not exhaustively retested |
| React Admin authorization smoke | PASS | Isolated browser rejected a customer, admitted a developer, restored session on refresh, and signed out. Production admin changes were not exercised |
| AI API and indexing tests | PASS | 30 passed and 8 subtests passed. Authenticated live catalog diagnostics returned 200 |
| Live recognition | FAIL | PostgreSQL catalog has 12 checked products and zero usable references, so its production FAISS index has zero vectors |
| Isolated OCR | PASS | Actual text extraction using the checked-in model weights and temporary dependency overlay. OCR remains unavailable in the running live-profile process |

Both Flutter analyzers reported zero errors and zero warnings, with 38
Customer and 33 Owner informational diagnostics. Both Flutter release builds
and the React build passed. The React large-chunk and Owner font notices
remain.

## Measured recognition

Dataset: ai_scanning/test_photos/manifest.json, three labeled holdouts,
four generated negatives, three blur samples expected to be rejected.
The source was the local evaluation SQLite catalog. Reference images were
copied and FAISS was built and reopened under disposable paths.
Ten vectors persisted and reloaded. OpenCLIP returned 512 dimensions.
YOLO ran but produced no detection box for the measured holdout, so
recognition used the full image. One two-product composition yielded
no match.

| Mode | Exact catalog row | Negative rejected | Blur rejected | Median | Max |
| --- | ---: | ---: | ---: | ---: | ---: |
| OCR disabled | 2/3 | 4/4 | 3/3 | 3.13 s | 8.82 s |
| OCR enabled | 2/3 | 4/4 | 3/3 | 3.85 s | 20.64 s |

The row difference was 101 versus 102. The rows belong to different shops
and share the same populated barcode, normalized name, brand, and size.
This is consistent with the customer grouping path. The test did not
establish the exact-row result in owner mode. These are sequential local
fixture timings and do not establish overall accuracy or a production SLA.

PaddleOCR 2.8.1 and PaddlePaddle 2.6.2 failed in the running environment
because protobuf 7.36.2 rejects the legacy generated descriptors and
imgaug uses np.sctypes removed by NumPy 2.4.6. In a temporary overlay,
NumPy 1.26.4, protobuf 3.20.2 and OpenCV headless 4.11.0.86 restored
actual OCR. OCR found four lines on the measured sample. The legacy
protobuf overlay is for offline validation. A production OCR profile needs
a maintained, dependency-consistent version set and combined inference tests.

## Security and incident follow-up

The project uses Supabase Auth for Google identity and Django for
password-based, worker, and administrative authorization. The Supabase
leaked-password setting only covers Supabase-managed passwords and is a Pro
feature. For Django password creation/reset, retain existing validators and
review a maintained offline compromised-password corpus before adding a
validator. Enabling Supabase password protection or changing which sign-in
methods are enabled requires separate approval.

Prior gateway review covered the retained 24-hour window. It did not
establish unauthorized access, and it cannot settle older exposure. The old
grants potentially exposed contact details, password hashes, worker-code
hashes, Django session records and privilege flags. Preserve remaining
provider logs and review admin/role mutations and anomalous authentication
before deciding scope. Evidence of disclosure should trigger scoped
password or worker-code resets and session invalidation. Evidence of
privilege tampering should trigger a targeted role reconciliation. Coordinate
any credential rotation, session invalidation or user notice separately.
No new evidence of compromise was obtained in this checkpoint.

Disabling the Data API would reduce the attack surface if the owner confirms
no external REST or GraphQL consumers. Test Supabase Auth callbacks together
with storage and any external integrations first. Request separate approval
before changing the setting. Keep the SQL gate for managed default-grant drift.

## Deployment and rollback

1. Run the new CI workflow and repeat authenticated Owner, Worker and Customer
   browser scenarios with disposable identities and a local email capture
   backend. Complete Google OAuth with a dedicated test identity.
2. Configure Django database credentials, Supabase project URL, existing JWT
   verifier and shared internal AI key through protected runtime settings.
   Verify exact CORS origins. Use the production WSGI/ASGI runner for deployment.
3. Build and stage React with the approved API origin. Redeploy React for the
   Admin form fix only after approval. Roll back to the prior React build if
   session regression appears. The Django SQLite launcher and AI test fixture
   changes do not require production redeployment.
4. Enroll real, catalog-bound reference images through the approved Owner
   workflow. Obtain separate approval for any production index rebuild.
   Stage the new FAISS index, ID map and provenance manifest together and
   retain the prior artifacts as a rollback set. Keep OCR disabled in the
   running profile until its dependencies are validated and approved.
5. Re-run the read-only SQL gate and check live auth and recognition before
   claiming production readiness. Application rollback must preserve RLS and
   revoked Data API privileges.

No production deployment, setting change, credential rotation, index rebuild,
or business record changes were made in this checkpoint.

## Product enrollment checkpoint

See [product enrollment and rollout](PRODUCT_ENROLLMENT.md) for the live
read-only checklist, source changes, authorization results, benchmark and
rollback steps. The live catalog still has no enrolled reference images.
The isolated FAISS and OCR tests passed but the running OCR startup and
authenticated Owner/Customer browser workflows remain unverified.
