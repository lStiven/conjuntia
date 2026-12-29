# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Residents and administrators of Colombian residential communities (_conjuntos residenciales_), plus gatehouse staff (porteros) as a third role already in the roadmap.

- Residents: check what concerns their unit today, invite visitors with a QR code, reserve common areas, file requests, vote in assemblies. Mostly on a phone.
- Administrators: create the community, load units (CSV), manage people, roles and permissions, set community rules, review what is pending, run assemblies. Mostly on a desktop with tables.
- Gatehouse: validate entries and packages quickly.

## Product Purpose

Mi Conjunto is one platform to run a Colombian residential community (residents, gate, assemblies, reservations and requests) without the WhatsApp chaos. The web app is a single-page app in Spanish (es-CO), with installability as a PWA as a goal (no manifest or service worker yet), over a modular-monolith FastAPI backend that owns every business rule. Success: residents and administrators finish everyday tasks in one place and trust what the screen says.

## Positioning

Built around Colombian community rules: one entry per QR even at two gates, one approved reservation per slot, assemblies with one vote per unit weighted by coefficient. Strict tenant isolation per community.

## Operating Context

- The community comes from the URL (`/c/$communityId/...`); a user may belong to several communities.
- Dates are shown in `America/Bogota`; coefficients are exact decimals shown as strings.
- Screens are built only when their backend endpoint exists; the backend's errors (401, 403, 404, 409, 422, 429) are shown to the user.
- Sketches and approved mockups are indexed in `docs/design/README.md` and live as private artifacts titled `MC · <n> ...` (for example "MC · 1 Boceto · Panel interno" and "MC · 5 Mockup · Fase 1").

## Capabilities and Constraints

- Stack: React 19, Vite, TypeScript, TanStack Router and Query, generated API client; tokens in `web/src/styles/`.
- Token system: the hour of Bogotá gives the colors (four moments of the day) and the person chooses light or dark; state colors (ok, warn, bad) are fixed. Rules in `docs/design/IDENTIDAD_VISUAL.md`.
- Texts live in one `texts.ts` per feature and are in Spanish (Colombia).
- Undecided: the author mentioned a `conjuntia` folder of current sketches; none was found in this workspace, so the artifacts above are the sketch source until it is located.

## Brand Commitments

The approved design system is a starting point, not a rule: the author is open to a redesign. Changes to the approved system are the author's call under `web/CLAUDE.md`. Product name: Mi Conjunto.

## Evidence on Hand

- `docs/design/README.md` (index of design artifacts), including the approved Phase 1 mockup (seven screens) and evidence screenshots of the implemented login and landing.
- Implemented features in `web/src/features/`: landing, identity, communities, platform, residents, preview.
- No testimonials, pricing or usage metrics exist; do not invent them.

## Product Principles

- The backend is the truth; the UI never invents behavior.
- Clarity for non-technical residents first, density for administrators second.
- A resource from another community looks like it does not exist.
- Every screen has honest empty, loading, error and permission states.

## Accessibility & Inclusion

Lint enforces `jsx-a11y`; light and dark modes are required. Target: WCAG 2.2 AA (`web/CLAUDE.md`).
