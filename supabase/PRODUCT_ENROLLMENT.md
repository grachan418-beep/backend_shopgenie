# ShopGenie product enrollment and rollout

## Production catalog inventory

A read-only PostgreSQL query confirmed that all 12 entries below are published,
have zero uploaded display and AI image rows, and are NOT_SYNCED. The current
live diagnostic also reported all 12 missing and live recognition had zero
vectors at the preceding checkpoint. Validate the exact package against the
owner's own catalog before enrolling it. IDs distinguish rows; they do not
establish product identity or grant access. Dev seed rows require explicit
confirmation that they should be enrolled.

| Product ID | Catalog name | Images required before enrollment | Validation | Index |
| --- | --- | --- | --- | --- |
| 1 | [DEV SEED] Masala Tea 250g | 1 display + 2–3 references | Awaiting images | Not synced |
| 2 | [DEV SEED] Butter Biscuits | 1 display + 2–3 references | Awaiting images | Not synced |
| 3 | [DEV SEED] Basmati Rice | 1 display + 2–3 references | Awaiting images | Not synced |
| 4 | [DEV SEED] Toned Milk 1L | 1 display + 2–3 references | Awaiting images | Not synced |
| 5 | Rice | 1 display + 2–3 references | Awaiting images | Not synced |
| 6 | Rice | 1 display + 2–3 references | Awaiting images | Not synced |
| 7 | Rice | 1 display + 2–3 references | Awaiting images | Not synced |
| 8 | Laptop | 1 display + 2–3 references | Awaiting images | Not synced |
| 9 | Hana | 1 display + 2–3 references | Awaiting images | Not synced |
| 10 | Rice | 1 display + 2–3 references | Awaiting images | Not synced |
| 11 | Laptop | 1 display + 2–3 references | Awaiting images | Not synced |
| 12 | Sanitizer | 1 display + 2–3 references | Awaiting images | Not synced |

## Owner checklist

1. Sign in as the authorized owner and open the product in Edit Product.
   Check the shop, brand, size, packaging variant and barcode. For ambiguous
   names such as Rice, use your own shop and exact packaging to identify
   the correct row before taking images.
2. Under Product reference photos, choose a display photo and add two or
   three distinct clear reference photos of the exact package. Capture the
   front and an angled or side view; use a different background or lighting
   for the third. Keep branding and size legible, avoid reflections and
   clutter, and include only one product. Keep evaluation photos separate.
   Each upload must be a still JPEG, PNG or WebP, no more than 5 MB and
   20 megapixels, and at least 224 pixels on each side.
3. Select Save photos. Check previews and select Refresh status. If enrollment
   failed, correct the images or configuration and choose Retry enrollment.
   To change the AI set, choose Replace AI photos and upload two or three
   new photos. A single reference can be removed when at least two remain.
4. Verify with a new photo. An owner scan should show the exact shop row.
   A global customer scan may group the same barcode and package across
   eligible listings and select another available shop as the primary offer.

## Approved rollout and rollback

Owner UI, Django and AI code changes are local. A coordinated rollout must
update Django and AI before serving the new Owner build. Production image
uploads and index rebuilds each require explicit approval. No schema change
is needed. Ensure Django MEDIA_ROOT and AI BACKEND_MEDIA_ROOT resolve to the
same authorized uploads in their deployment, preserve the internal API key
and read-only catalog role, and verify the configured PostgreSQL catalog
fingerprint. Verify Auth and protected image access on staging.

Start with a small explicitly approved pilot. Use only verified product
photos and matching catalog rows. Save a secure snapshot of affected product
and image rows, existing media files, and each original index artifact as a
set. If a rebuild is necessary, build offline against the same authoritative
catalog and use different artifact paths. Confirm image counts, provenance,
embedding dimensions, checksums, restart/reload, and owner/customer behavior.
Switch the index, ID map and manifest together during a short service
maintenance window. Roll back by stopping the replacement process and
restarting the prior release with its verified original artifact paths.
A file or catalog rollback must use the approved records and snapshots only.
Do not create fake production references or reuse vectors across catalogs.

PaddleOCR can be tested with the existing model weights using a disposable
Python overlay. The validated Windows fixture combination was PaddleOCR 2.8.1,
PaddlePaddle 2.6.2, NumPy 1.26.4, protobuf 3.20.2 and headless OpenCV
4.11.0.86. Install only the three compatible wheels into a temporary pip
--target directory and set PYTHONPATH for the test process. Verify real text
extraction before benchmarking. Do not use the legacy protobuf overlay for a
production restart. The running service keeps its graceful OCR fallback
until a maintained, dependency-consistent profile is approved.

No production settings, data, permissions, or FAISS files were changed.

## Local validation checkpoint

A clean local SQLite evaluation catalog, nine reference photos and ten
labeled evaluation images produced ten vectors. The index, its checksum
manifest and its shop/product ID mapping reopened successfully. The three
original holdouts had different file hashes from every enrolled reference.
Actual OpenCLIP and isolated PaddleOCR ran with the existing model weights.

- Shop-scoped exact Top-1: 3/3. Zero wrong-shop returns on these three cases.
- Global visual Top-3: 3/3 before OCR re-ranking.
- Unknown rejection: 4/4, false acceptances 0/4. Blurred rejection: 3/3.
- Dimmed holdouts: 3/3. 15-degree rotated holdouts: 3/3. Partially covered
  holdouts: 2/3, with one safe no-match.
- Index build 6.73 s. Across the ten baseline requests, median 0.963 s,
  nearest-rank p95 2.432 s. With only ten samples the measured p95 equals
  the slowest request. These small results do not establish the 95% target.
- One earlier two-product fixture returned no match. The pipeline supports
  single-product recognition.

The prior global result for fixture 101 selected row 102. The two rows
share the populated barcode, normalized product name, brand and size, but
belong to different shops. Global availability grouping can choose either
public listing. With the owner shop scope the same holdout returned 101.
The automated regression also checks separate stock and prices.

The new photo API verifies shop permissions on listings, previews, uploads,
deletion and retry. Tests cover an invalid replacement retaining the old
display, attempts to move a product to another shop, image count limits
and scheduling retry only after commit. Local Django debug media serving
blocks raw AI paths. A production media proxy must enforce the equivalent
rule before exposing any private reference files. Public display images can
continue using the existing media route.

The isolated Owner browser run exercised the real login gate. A Django-made
Owner token was rejected by the protected profile endpoint because Owner
sessions require a verified Supabase token. This restriction is preserved.
Complete authenticated Owner and Customer browser testing with an authorized
non-production Supabase project and test identity. Never point disposable
browser tests at real business records.

The production SQL security gate passed read-only. CI remains unverified on
GitHub. The live AI deployment, its OCR runtime and FAISS files were untouched.

Browser smoke passed for a synthetic shopkeeper using the normal access-code
flow. The worker opened the assigned shop inventory and updated a fixture
product from 10 to 11 units. The isolated Owner sign-in remained blocked by
the verified Supabase-owner-token requirement; the enrollment screen was
not authenticated in Chrome. Temporary browser listeners were stopped.

The FastAPI TestClient verified authenticated OCR-enabled owner inference
with the persisted index and actual models. A fresh HTTP service startup
attempt did not finish initialization within its wait window. Importing
Paddle before Torch on retry hit Windows error 127 loading torch shm.dll.
Production OCR activation remains unverified. The existing service was
preserved.

Current test results: 36 targeted Django product, image, and AI integration
tests passed, plus a focused rerun of the image limit and retry test.
The full AI suite passed 31 tests and 8 subtests. Customer and Owner Flutter
passed 137 and 41 tests respectively. Changed Owner components passed targeted
analysis. The isolated Owner web release and React production builds passed.

The full disposable Django suite subsequently passed all 264 tests
with no system-check issues. The Owner configuration message now states
that a configured Supabase project is required, matching the existing
authorization rule.
