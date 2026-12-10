# Frontend sprint 02 — evidence and scope

Implemented: real local login/password/TOTP form; cookie session restore through /auth/me; CSRF kept in React memory; CSRF logout; protected owner/admin jobs list; single-file multipart upload with repeated FACE/TEXT/VOICE fields and optional demo profile; errors, retry, indeterminate upload state, focus management; id, selected features, expiry and probe metadata; SAFE_BLOCKED with no original preview/download/export. Recovery role does not expose import UI; server denial checked independently.

API types generated from contracts/openapi.json 0.2; generator handles references, union/null, arrays, objects and unconstrained validation-input fields. Unsupported shapes still throw. No duplicated hand-maintained API response interfaces.

Nginx: forwarded original Host for same-origin policy; max257MiB request allowing multipart overhead (server file limit256MiB authoritative); request buffering off, HTTP1.1 upstream, readtimeout120s. Root controls tmpfs mounts. TLS production is outside this frontend sprint.

Checks after final source changes: format:check, api:check, ESLint,12Vitest tests,TypeScript/Vite productionbuild,diff--check PASS (frontend-checks-final.txt). npm audit PASS0vulnerabilities (frontend-audit.txt); compatible transitive fixes for cross-spawn/minimatch after registry audit flagged prior lock versions. Prettier is dev-only.

Playwright mocked2PASS: form, emptylist, required features, valid/invalid synthetic upload response, focus, mobile no horizontaloverflow, logout. Synthetic mocked upload bytes are deliberately not real media; real MP4/MOV/MP3 exercised separately.

Real editor/recovery split Playwright2PASS49.8s: actual password+TOTP UI, HttpOnly/Strict cookie, MP4 browser upload, MOV/MP3 API upload, SAFE_BLOCKED/id retrieval, fake extension/corrupt422, missingCSRF403, reloadsession, logout401; recoveryrole noimportUI and serverupload403. This test checks the encrypted-import endpoint, not direct on-disk ciphertext; encryption proof belongs to backend/storage checks.

Earlier real attempts: first FAIL connectionrefused after /ready200 during webrestart; second combined editor+manualrecoverycontext timedout and finallycontext.close masked primary pendingstep, reportedelapsed13.4min. No evidence proves sleep/hostcause. Splitting independent browserfixturetests removed manualcontextteardown; subsequentrunpassed. Keep earlierfailures in frontend-validation.txt.

Privacy: no tokens in localStorage/sessionStorage; no originalpaths in UI; no console credentials; real E2E reads ignored private accountJSON and computesTOTP inNode, uses no secret locator.fill logs, clearspassword/TOTP in finally before errorcontext snapshots. Realtests disable automatictrace/video/screenshots; deliberate screenshots occur only before credentialentry or after login. Own text artifacts scan found0privatepassword/TOTPsecretmatches.

Screens: login.png(emptyform), dashboard-mocked.png, dashboard-mobile-mocked.png, dashboard-compose.png(realimport). Visually checked desktop/mobile. Full WCAG2.1AA audit not performed; keyboard/focus/reducedmotion/mobile are baseline checks. No recall/biometric/reidentification/4K/live15s claims. Progress is indeterminate, not a fabricated percentage.
Final all4 Playwright PASS43.5s, no skips, on final rebuilt Compose image. Exact h1 locator fixes recovery empty-list ambiguity in first final run; no application change. Format/api/lint/diff checks passed after selector fix. Final screenshot set refreshed. See frontend-e2e-final.txt and frontend-privacy.txt.
