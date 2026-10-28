# Decisions

1. Fixed stack: Python/FastAPI, React/TypeScript, PostgreSQL, Kafka, Docker Compose, AWS EC2 + private S3, dbt, GitHub Actions.
2. Server: m7i-flex.large (8 GiB). Smaller free-plan types (1-2 GiB) cannot hold PostgreSQL, Kafka, workers, and dbt together.
3. One Kafka broker and one PostgreSQL instance: a portfolio demo, not highly available.
4. Earlier planning docs (Snowflake, Kafka Connect) are superseded and removed; they remain in git history.
5. Deploy key scoped to this repo only. Private key stays on the server.
6. Free plan ends after 6 months or when credits run out; export code, screenshots, test evidence, and demo video before then.
7. Stop server to pause compute (disk keeps using credits); terminate to remove it.
