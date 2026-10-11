# SkilloraX Frontend Prototype

## Files
- `index.html` — public landing page and demo interactions
- `educator.html` — educator dashboard prototype
- `admin.html` — admin dashboard prototype
- `logo.jpeg` — original TEXA Champs logo, intentionally preserved unchanged

## Run locally
Keep all four files in the same folder and open `index.html` in a browser. For best results, use VS Code with the Live Server extension.

## Important current limitations
This is a frontend prototype. Its demo data and state use browser `localStorage`; that is not shared securely across users or devices and is not a production database. Login/roles, course access, payments, and uploads are not production-secure until connected to a backend, database, payment verification, and AWS S3 with authorization. Do not use real passwords or payment information in this prototype.

The existing `texa_*` localStorage key names have intentionally been retained to avoid breaking demo data already saved in the browser. They are internal compatibility keys, not visible branding.
