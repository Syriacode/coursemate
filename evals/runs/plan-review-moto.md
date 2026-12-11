**Security problems**
- **The database disk is not encrypted.** The plan never sets `storage_encrypted` on `aws_db_instance.db`, so it defaults to `false`. Add `storage_encrypted = true`. Encryption can't be turned on later without rebuilding the database from a snapshot.
  → **REAL.** `database.tf` never sets it. Encryption costs nothing extra, so even the lab could turn it on.
- **A deleted secret is gone at once.** `aws_secretsmanager_secret.bedrock_api_key` has `recovery_window_in_days = 0`, so a `destroy` or a typo deletes the Bedrock key with no way to restore it. That's tolerable in a lab if you can make a new key, but it's a deliberate trade-off.
  → **KNOWN.** Deliberate (`secrets.tf`): otherwise the name stays reserved and the next apply fails.
- **The database can't be recovered.** `backup_retention_period = 0`, `skip_final_snapshot = true` and `deletion_protection = false` mean the notes database has no backups, and a destroy keeps no final snapshot. That's fine if you can re-ingest the notes, but don't keep anything there you can't rebuild.
  → **KNOWN.** A lab choice: the notes can be ingested again.
- **Minor exposure:**
  - The app container gets a public IP. Only `203.0.113.7/32` can reach port 8000, but that is a documentation-only address. If this isn't a placeholder from the moto run, your laptop can't reach the app either.
    → **KNOWN.** A lab choice; 203.0.113.7 is the placeholder used on moto.
  - Outbound traffic is open to everything (`0.0.0.0/0` on all protocols).
    → **REAL.** In production I would narrow it, for example with VPC endpoints.
  - ECR image tags can be overwritten (`MUTABLE`).
    → **REAL.** In production each image would get its own tag; the lab reuses `latest`.
  - The good parts: the database is private and only accepts the app's security group, and the IAM policy allows only `GetSecretValue` on two specific secrets.
    → **Correct**, and not a problem to fix.

**Costs money every hour** (rough us-west-2 on-demand prices from memory; check the AWS pricing page)
- **RDS `db.t4g.micro`:** about $0.016/h, plus 20 GB of gp3 storage at about $2.30 a month. It runs until you destroy it, though the free tier may cover it. This is the biggest charge.
  → **KNOWN.** The rates match the guide. "Free tier may cover it" is **WRONG** for this plan of work: on the Free plan it uses up credits.
- **Fargate task, 0.25 vCPU and 0.5 GB, `desired_count = 1`:** about $0.012/h. During a deploy, `deployment_maximum_percent = 200` briefly runs two tasks.
  → **KNOWN.** Close to the guide's $0.0123 an hour.
- **Smaller charges that never stop:**
  - The task's public IPv4 address: about $0.005/h.
    → **KNOWN.** Cheaper than a NAT gateway or load balancer.
  - Secrets Manager: $0.40 a month per secret.
    → **KNOWN.** The guide's cost table leaves this out.
  - The total is about $0.035/h, or roughly $25 a month.
    → **KNOWN.** The guide says about $0.037 an hour, $27 a month.
  - There's no NAT gateway or load balancer, which are the usual surprise costs.
    → **Correct.**

**Replaced or destroyed**
- Nothing found. The plan adds 14 resources and changes or destroys none. `data.aws_iam_policy_document.read_secrets` is only a read during apply.
  → **Correct** for this plan. It was made without the budget email, so there is no budget alarm in it.

---

Marks (→) were added by Claude Code at my request. REAL = change it in production, KNOWN = a lab choice.

**Missed:** the app serves plain HTTP (no HTTPS) on port 8000. **REAL** for production.
