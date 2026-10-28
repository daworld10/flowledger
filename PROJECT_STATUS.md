# Project status (updated 2026-10-28)

## Verified
- AWS Free account plan created; Free Tier page shows $100 credit balance.
- EC2 m7i-flex.large (2 vCPU, 7.6 GiB RAM, 30 GiB disk), Amazon Linux 2023, us-east-2.
- Security group: only SSH (22) from one /32 address. No database or broker ports open.
- Git 2.50.1, Docker 25.0.14, Docker Compose v2.29.7 on the server; hello-world ran.
- Private S3 bucket created, Block all public access = on, SSE-S3 encryption.
- GitHub repo is private; server pushes via a repository-scoped deploy key.

## Not done
- No application code, migrations, tests, Kafka, or PostgreSQL yet.
- Budget alert email not yet confirmed as verified.
