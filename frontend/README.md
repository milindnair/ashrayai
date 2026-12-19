# AshrayAI frontend — shadcn/ui edition

This is the updated Next.js frontend source for the AshrayAI mobile-first PWA. It replaces the earlier custom-only UI controls with a local shadcn/ui component set while retaining the existing API integration and page routes.

## What changed

- Added `components.json` configured for the shadcn `new-york` style, JavaScript, Tailwind CSS v4, and Lucide icons.
- Added local shadcn-style component source in `src/components/ui/`: Button, Card, Input, Textarea, Badge, Label, Separator, Skeleton, Avatar, Checkbox, Dialog, Select, Tabs, and Alert. Added Sonner toast notifications and the branded `AshrayLoader` component.
- Added `src/lib/utils.js` with the standard `cn()` helper (`clsx` + `tailwind-merge`).
- Updated the login, citizen home, voice report, shelter discovery, shelter details/booking, request timeline, profile, volunteer landing page, and admin landing page to use the shared UI components.
- Added a small forest-green / warm-sand theme using Tailwind CSS v4 CSS variables.
- Added `sonner` toast notifications for request submission, photo upload, voice transcription, shelter reservation and errors.
- Added a branded spinner, an App Router `loading.js` fallback and map-loading feedback.
- The shelter map opens at the seeded Delhi shelter cluster and fits all returned shelter markers on load.
- The incident submission endpoint now returns triage/allocation details and the frontend displays the matched shelter and reservation status in toasts and request history.

> shadcn/ui is a source-code component system, not a single runtime UI package. The components are included as editable source files in `src/components/ui/`, and their Radix/UI dependencies are listed in `package.json`.

## Requirements

- Node.js 20.9 or newer
- npm
- The updated FastAPI backend from the Strands/Bedrock backend bundle, running on port `8000` by default

## Setup

1. Extract this ZIP into your Next.js project directory, or use it as the full frontend project.
2. Set the backend URL in `.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

3. Install dependencies:

```bash
npm install
```

4. Start the frontend:

```bash
npm run dev
```

5. Open `http://localhost:3000`.

To create a production build:

```bash
npm run build
npm run start
```

## Add more shadcn components later

The `components.json` file is already configured. For additional components, run commands such as:

```bash
npx shadcn@latest add dropdown-menu
npx shadcn@latest add sheet
npx shadcn@latest add sonner
```

Review generated components before replacing existing local components with the same name.

## Main routes

| Route | Purpose |
|---|---|
| `/` | Demo role selection: Citizen, Volunteer, Admin |
| `/citizen` | Citizen home, location, notifications, voice intake CTA, nearby shelters |
| `/citizen/report` | Audio recording, transcription review, photo evidence, location and incident submission |
| `/citizen/explore` | Shelter map, search, available-bed filter, list view |
| `/citizen/shelters/[shelterId]` | Shelter detail, verified bed counts and bed request dialog |
| `/citizen/requests` | Past requests and progress stepper |
| `/citizen/profile` | Citizen profile and navigation to requests |
| `/citizen/profile/details` | Profile details |
| `/volunteer` | Volunteer starter landing page |
| `/admin` | Admin starter landing page |

## Backend compatibility

The frontend uses the API client in `src/lib/api.js` and expects these FastAPI routes from the updated accompanying backend:

- `GET /api/health`
- `GET /api/shelters`
- `GET /api/shelters/{shelter_id}`
- `POST /api/transcriptions` and `GET /api/transcriptions/{job_id}`
- `POST /api/uploads/photo`
- `POST /api/incidents` (persists, triages, matches and attempts an atomic reservation)
- `GET /api/requests?user_id=...`
- `POST /api/reservations`
- `DELETE /api/reservations/{reservation_id}`
- `POST /api/reservations/{reservation_id}/check-in`
- `GET /api/uploads/presign`

Keep AWS credentials on the backend only. Do not put AWS keys in `.env.local` or any `NEXT_PUBLIC_` variable.

## Important prototype notes

- The login screen is a demo role selector, not authenticated sign-in. Add Cognito (or another identity provider), verify JWTs in FastAPI, and authorize roles on the server before production deployment.
- Demo shelter values and map points are illustrative. They are not verified real-world shelter availability.
- A successful request means beds were temporarily reserved. Beds should only transition to occupied after caretaker check-in.
- Volunteer and Admin routes are starter landing pages; they do not yet implement complete field verification or control-room operations.
- Microphone, camera, and geolocation require browser permissions. Use HTTPS outside localhost.
- npm dependency installation and a production Next.js build should be run in your development environment. This workspace could not complete `npm install` because package registry access timed out, so runtime compilation could not be verified here.
