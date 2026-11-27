# SkilloraX — AWS Deployment and Cost Guardrails

> **Status:** Planning & guardrails document. Render deployment preparation is configured cleanly in `render.yaml` and `Backend/build.sh` (see [Render Deployment](Render-Deployment.md)), while AWS infrastructure (S3, CloudFront, EC2, IAM, CloudWatch) remains planned for upcoming milestones and has not been provisioned yet.

## 1. Account Context and Guardrails

Observed point-in-time AWS Free Plan context recorded during Milestone 1 planning:
- Free Plan dashboard showed USD 100.00 credits remaining (181 days remaining, end date 24 May 2027) and USD 0.00 current-month cost.
- AWS project showed two project members and zero IAM users.

Treat these as point-in-time observations, not guarantees of future quota or service eligibility. Always recheck the AWS Billing / Free Plan dashboard before creating any cloud resource, and coordinate with the AWS project owner when elevated permissions are required. Do not create long-lived IAM users/access keys unnecessarily.

---

## 2. Planned AWS Services

1. **IAM:** Least-privilege EC2 instance role and Lambda execution role.
2. **AWS Budgets:** Credit/spend alerts and monthly cost visibility.
3. **Amazon S3:** Private course asset bucket (videos, PDFs, thumbnails, generated certificates).
4. **Amazon EC2:** Django API host (only after verifying current Free Plan eligibility and instance quotas).
5. **Amazon CloudWatch:** Application, EC2, and Lambda logs, metrics, and alarms.
6. **AWS Lambda:** Lightweight S3 event processing (metadata/validation; never used to bypass backend enrollment authorization).
7. **Amazon CloudFront:** Content delivery for approved assets; private media must require signed access.

---

## 3. Region

- Use `ap-south-1` (Mumbai) for regional resources if each required service and quota is available under the account's Free Plan.
- CloudFront is a global service.
- Confirm region availability in the AWS console prior to provisioning.

---

## 4. Target Deployment Topology

```text
Vercel (Frontend static HTML/CSS/JS)
  -> HTTPS API requests
EC2 (Nginx + Gunicorn + Django REST API, using EC2 IAM instance role)
  -> PostgreSQL (Neon initially; no AWS RDS assumed free)
  -> Private S3 bucket (presigned upload/download URLs)
     -> S3 events -> AWS Lambda (metadata/validation)
  -> CloudWatch (logs/metrics)
  -> CloudFront (after signed media access is verified)
```

---

## 5. Cost Safety Rules

- Do not upgrade the AWS Free Plan without explicit approval.
- Before creating any resource, verify Free Plan eligibility, quota, region availability, credit coverage, and post-plan pricing.
- Never assume a service is free solely because it carries a Free Tier label.
- Avoid NAT Gateways, load balancers, paid support plans, oversized EBS volumes, high-volume egress, and unnecessary public IPv4 addresses unless costs are checked first.
- Keep test media small and configure S3 lifecycle/cleanup rules for incomplete/abandoned uploads.
- Delete unused test resources and snapshots promptly.
- Configure budget/credit alerts where permissions permit (remembering budgets are alerts, not hard spending caps).
- Maintain a database and asset export/backup plan prior to Free Plan expiration.

---

## 6. Secrets and Environment Security

- Store `DJANGO_SECRET_KEY`, `DB_NAME`/`DB_USER`/`DB_PASSWORD`/`DB_HOST`/`DB_PORT` (or `DATABASE_URL`), `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_CURRENCY`, and `RAZORPAY_ENABLED` only in server-side environment configuration (never in `Frontend/` JavaScript or Git).
- Never expose `RAZORPAY_KEY_SECRET` or `RAZORPAY_WEBHOOK_SECRET` in API responses or browser storage; only `RAZORPAY_KEY_ID` is passed to the checkout client.
- Keep Razorpay Test Mode (`rzp_test_*`) and Live Mode (`rzp_live_*`) keys/webhook secrets strictly separated per environment.
- Ensure `/api/payments/webhook/` is served behind HTTPS in production so Razorpay webhooks verify signatures cleanly over TLS.
- For cloud PostgreSQL deployments (e.g. AWS RDS or Neon), set `DB_SSLMODE=require` (or `?sslmode=require` in `DATABASE_URL`) and `DB_CONN_MAX_AGE=600`.
- Prefer EC2/Lambda IAM roles over static AWS access keys.
- In production, set `DJANGO_DEBUG=False`, configure exact `DJANGO_ALLOWED_HOSTS` and `CORS_ALLOWED_ORIGINS` (including `https://skillora-x.vercel.app`), and enforce HTTPS and secure cookie/token handling.
