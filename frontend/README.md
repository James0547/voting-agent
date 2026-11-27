# React + Vite

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and Oxlint's TypeScript related rules in your project.

## Voting authentication and roster printing

Voter registration enrolls a platform passkey through the browser. At voting time,
the voter enters their ID and PIN and confirms with that same device passkey; no
new face photo is taken. The device may use a fingerprint, face unlock, or its
configured screen lock, so the browser cannot guarantee which biometric method
was used. WebAuthn requires HTTPS in production (localhost is allowed for local
development).

Set the backend `FRONTEND_URL` to the exact frontend origin. The optional
`WEBAUTHN_ORIGIN` and `WEBAUTHN_RP_ID` settings override the WebAuthn origin and
domain, respectively. Configure `ADMIN_USERNAME` (defaults to `adminvote`) and
`ADMIN_PASSWORD` on the backend. Admin sign-in is required for voter/candidate
management, election settings, results, and voter ID/PIN viewing. Admin sessions
expire after eight hours.
Existing voters enrolled with the old simulated fingerprint flow can be
re-enrolled by name to enroll a real passkey while retaining their ID and PIN.

The admin voter roster can be printed or saved as PDF from the browser's print
dialog; the roster printout contains voter names only. Duplicate checks reject
reused exact photo files and duplicate names; they do not recognize the same
person in different photographs.
