# Supabase authentication and database setup

The Flutter owner app authenticates directly with Supabase Auth. It sends its
Supabase access token to Django as `Authorization: Bearer <access-token>`.
Django validates the token signature, issuer, audience, and expiry before
allowing a protected request. Worker sign-in continues to use the existing
Django worker-token flow.

## Supabase dashboard

1. Create or select the Supabase project.
2. Under **Authentication → Providers → Email**, enable Email and require
   email confirmation. Configure the confirmation email template to use the
   supplied confirmation URL.
3. Under **Authentication → URL Configuration**, set the Site URL to the
   deployed web URL (or a local development URL). Add these exact mobile
   redirect URLs to the allowed Redirect URLs:
   - `com.example.shopgenie://login-callback/`
   - `com.example.shopgenie://reset-password/`
4. Under **Authentication → Attack Protection**, turn CAPTCHA protection off.
   The Flutter app does not collect or send CAPTCHA tokens.
5. From **Project Settings → API**, copy the Project URL and the public anon
   key. Put them in `app/applet/.env` as `SUPABASE_URL` and
   `SUPABASE_ANON_KEY`. The anon key is intended for the client; never put the
   service-role key in Flutter.
6. Copy the Supabase Postgres **Transaction pooler** connection string (port 6543,
   transaction pooling) from **Connect → Connection String**. Use it as
   `DATABASE_URL` in the Django `.env`. URL-encode special characters in the
   database password.
7. Get the project JWT secret from **Project Settings → API → JWT Settings**.
   Set it as `SUPABASE_JWT_SECRET` in Django. If the project uses asymmetric
   signing keys, configure the JWKS endpoint instead using
   `SUPABASE_JWKS_URL=https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json`.
   Keep both signing credentials and the database URL in the backend `.env`
   only.

## Environment and schema

Copy each `.env.example` to `.env` and fill in real values. The Flutter
configuration is an asset in the app package and must exist before building.
The Django settings prefer `DATABASE_URL`; legacy `DB_*` fields remain only
for local development. Pooler connections use `CONN_MAX_AGE=0` and disable
server-side cursors.

Before any migration, inspect the target URL without printing its password,
confirm it points to the intended Supabase project, and take a database
backup. Review pending migrations first:

```powershell
python manage.py showmigrations
python manage.py migrate --plan
```

Apply migrations only after review and approval:

```powershell
python manage.py migrate
python manage.py createcachetable shopgenie_cache
```

The Supabase profile migration is additive. `Profile.supabase_user_id` stores
the Supabase auth UUID and links to the existing Django owner row. On the first
authenticated API request, Django links a matching existing owner by email or
creates an owner/profile/shop record from the signed token identity and its
registration metadata. Existing owner/shop data is not deleted or migrated
automatically. Resolve any email/role conflicts rather than bypassing them.

The project JWT secret/JWKS verifies access tokens only; Django does not use a
service-role key and does not connect to Supabase Auth tables. `ALLOWED_HOSTS`
and `CORS_ALLOWED_ORIGINS` must contain only the deployment's required hosts
and browser origins.

## Full-flow check

1. Copy `app/applet/.env.example` to `app/applet/.env`, fill in the project URL,
   anon key, and Django API URL; copy the backend `.env.example` to `.env` and
   fill in the database and JWT settings.
2. Apply the reviewed Django migrations and start Django:

   ```powershell
   cd "R:\shopgenie backend\shopgenie_unified"
   python manage.py migrate
   python manage.py runserver 0.0.0.0:8000
   ```

3. Run the Flutter app from its package directory:

   ```powershell
   cd "R:\shopgenie-main\app\applet"
   flutter pub get
   flutter run
   ```

4. Register an owner with a name, shop name, email, and password. Open the
   Supabase confirmation link on the device. It returns through the configured
   app deep link.
5. Sign in, then verify the app can load its profile and other protected API
   data. A direct profile check can be made with the current Supabase access
   token:

   ```powershell
   curl.exe -H "Authorization: Bearer <access-token>" http://127.0.0.1:8000/api/profile/
   ```

6. Use **Forgot password?**, open the Supabase recovery link on the device,
   choose a new password, and sign in again. Use the profile menu to sign out.

Do not put real `.env` files, JWT secrets, database passwords, or service-role
keys in source control or client builds.
