# Phase 3 Thu — Ship CourseMate to AWS (step-by-step guide)

> Read the **Project overview** first, on its own, before you open a terminal. It teaches today's ideas with small
> examples you can work out on paper. The steps start at Step 0.
>
> **Two days.** **Part A** (day 1, Steps 0–2, about 2–2.5 hours, **$0, no AWS account**): you put CourseMate in a
> container, write its whole AWS setup in **Terraform**, and create and destroy it on a **fake AWS** that runs on
> your laptop. **Part B** (day 2, Steps 3–5, about 2–2.5 hours): a release gate, a policy check on every plan, CI,
> and a headless Claude review; then, **optionally**, the real deploy on a new AWS account on the **Free plan**, one
> question answered through **Amazon Bedrock**, and `terraform destroy`. On day 2, re-read this overview and answer
> **Check your understanding** at the end **before** you start Part B.
>
> Size cap: 6 steps, one thing you type by hand (`infra/network.tf`, the two firewalls), one big idea
> (**infrastructure as code**).

---

## Project overview

### 1. What you've built so far (in plain words)

- **CourseMate (Nov 11–27):** your notes are cut into **chunks**, turned into vectors (`nomic-embed-text`, 768
  numbers each) and stored in **Postgres + pgvector**. A question pulls back the closest chunks and a model answers
  only from them, with citations. `py -m coursemate serve` runs the **FastAPI** app: the chat page at `/`, streaming
  answers at `/api/chat`, and a **health check** at `/api/health` that answers `{"status": "ok", ...}`.
- **Providers (Nov 16):** `--llm` picks the answer model: `ollama`, `openai`, `anthropic` or `fake`. The `openai` one
  speaks the **OpenAI Chat Completions** format to whatever `OPENAI_BASE_URL` says.
- **Guardrails (Nov 27):** poisoned notes are quarantined, sources tagged, links checked.

All of it runs on your laptop: Postgres in `docker compose`, models in Ollama. Today CourseMate gets a home on the
internet, built from **files** instead of clicks, and you meet the AWS pieces the Solutions Architect exam is about.

### 2. The ideas you need today (work these on paper)

#### 2a. Infrastructure as code: write what should exist, let the tool work out the steps

Clicking in the AWS console works once. Nobody can review it, repeat it, or delete exactly what you made. **Terraform**
keeps the setup in text files (`.tf`) that say **what should exist**, and works out the API calls itself:

```text
 write    .tf files     "one database; one firewall that allows port 8000 from my IP; ..."
 plan     compare       what the files want   vs.   what the state file says exists   ->   a list of changes
 apply    do it         call the AWS API, then record what now exists in the state file
 destroy  undo it       delete everything the state file lists
```

On paper: the files want firewalls A and B. The state file says only A exists, and A allows port 80, not 8000. The
state also lists a firewall C that you deleted from the files:

```text
 resource   files want      state has       plan says
 A          port 8000       port 80         ~ update in-place   (80 -> 8000)
 B          exists          (nothing)       + create
 C          (nothing)       exists          - destroy
 Plan: 1 to add, 1 to change, 1 to destroy.
```

Two more things you'll see in plans: `-/+` means "can't be changed in place, so delete and re-create" (a database
replaced is a database emptied: always read the plan), and `(known after apply)` means AWS picks the value (an ID, an
address). The **state file** (`terraform.tfstate`) is Terraform's memory of what it made. It's git-ignored; teams keep
it in shared, locked storage (an S3 bucket); for a lab, a local file is fine.

#### 2b. Where each piece goes

| On your laptop today | On AWS (Part B) | Why |
|---|---|---|
| `py -m coursemate serve` | the same code as a **container image** in **ECR**, run by **ECS Fargate** | AWS runs the container; no server to manage |
| Postgres + pgvector in `docker compose` | **RDS for PostgreSQL** 17 (`db.t4g.micro`), pgvector built in | patches and disks handled by AWS |
| the password `coursemate` in a file | a password RDS makes itself and keeps in **Secrets Manager** | no human ever sees or types it |
| `qwen2.5:3b`, `nomic-embed-text` in Ollama | `gpt-oss-20b` and **Titan Text Embeddings V2** on **Amazon Bedrock** | a small Fargate task has no GPU; Bedrock bills per token |
| "is it up?" = you look | ECS calls `/api/health` every 30 s; a **budget alarm** emails you | someone must watch when you don't |

The answer model is a **config change**, as the roadmap promised: Bedrock has an **OpenAI-compatible** endpoint, so
the cloud runs `--llm openai` with `OPENAI_BASE_URL=https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1`.
Embeddings need one small new class, `BedrockEmbedder`, because Ollama won't be there. The cloud index uses 512
numbers per vector, in its own database, so it never mixes with your local 768-number index.

#### 2c. The two firewalls on paper (the file you'll type)

A **security group** is a firewall around one resource. It lists what may come **in** (ingress); everything else is
dropped. A rule's source is an **address range** (CIDR) or **another security group**.

CIDR on paper: an IPv4 address has 32 bits. `203.0.113.7/32` says "all 32 bits must match": exactly one address.
`203.0.113.0/24` fixes the first 24 bits: the 256 addresses `203.0.113.0`–`203.0.113.255`. `0.0.0.0/0` fixes nothing:
the whole internet.

Today's two groups (in the examples, your laptop's public IP is `203.0.113.7`):

```text
 app  (the Fargate task)   ingress: port 8000 from 203.0.113.7/32
 db   (RDS Postgres)       ingress: port 5432 from security group "app"      (no address range at all)
```

Trace four packets: which group guards the target, and does a rule match?

| # | From | To | Matching rule? | Result |
|---|---|---|---|---|
| 1 | your laptop `203.0.113.7` | app :8000 | 8000 from `203.0.113.7/32` | **allowed** |
| 2 | a stranger `198.51.100.9` | app :8000 | not inside the `/32` | **dropped** |
| 3 | the app task | db :5432 | 5432 from group `app` | **allowed** |
| 4 | your laptop `203.0.113.7` | db :5432 | no rule names any address | **dropped** |

Packet 4 is the point: even you can't reach the database. Only something wearing the `app` badge can, and the
database has no public address either (`publicly_accessible = false`). That's **least privilege** for networks, and
it's exam Domain 1 (30%).

#### 2d. What it costs

On-demand prices in `us-west-2` (Oregon, closest to Phoenix), checked Dec 6, 2026. They change; in Step 4 you read
the real bill.

| Piece | Rate | Per hour |
|---|---|---|
| Fargate 0.25 vCPU | $0.04048 per vCPU-hour × 0.25 | $0.0101 |
| Fargate 0.5 GB | $0.004445 per GB-hour × 0.5 | $0.0022 |
| RDS `db.t4g.micro` | about $11.68 a month ÷ 730 hours | $0.0160 |
| RDS disk, 20 GB gp3 | $0.115 per GB-month × 20 ÷ 730 | $0.0032 |
| 1 public IPv4 address | $0.005 per hour | $0.0050 |
| **total while it runs** | | **about $0.037** |

A 3-hour session: about **$0.11**. Forgotten for a month (730 hours): about **$27**. Hence a **$5 budget alarm**, and
**destroy** at the end of every session. A **NAT gateway** (about $0.045/hour) or a **load balancer** (about
$0.0225/hour) would each cost more than the whole table, so the task gets a public IP instead: fine for a lab, not
for production (the README says so).

Bedrock bills per token. One answer is about 1,500 tokens in and 300 out on `gpt-oss-20b` ($0.07 and $0.30 per
million): 1,500 × 0.07 / 1,000,000 + 300 × 0.30 / 1,000,000 = $0.000105 + $0.00009 ≈ **$0.0002**. A thousand answers
cost 20 cents.

On the **Free plan**, all of this comes out of your $100–$200 of credits, and AWS can't charge your card: when the
credits run out (or after 6 months) the account closes unless you upgrade it. **Don't upgrade it.** And remember: a
budget alarm only **emails** you; only `terraform destroy` stops the meter.

#### 2e. A fake AWS for Part A

**moto** is a free Python program that answers AWS API calls on `http://localhost:4566` and keeps what you "create"
in memory. Terraform can't tell the difference, so the same `.tf` files run against it with no account, no card and
no risk. One environment variable decides where every call goes:

```text
 AWS_ENDPOINT_URL=http://localhost:4566     -> every AWS call goes to moto on your laptop
 (not set)                                  -> every AWS call goes to the real AWS
```

What moto does **not** do: start your container or a database. It records them. So Part A proves the **recipe** is
complete (every name, reference and permission wired up); Part B proves it **works**.

### 3. What we'll build (the parts and how they fit)

```text
                      ┌──────────────────────── AWS us-west-2, default VPC ─────────────────────────┐
 your laptop          │                                                                              │
 203.0.113.7 ──:8000──▶ [sg app] ECS Fargate task ──:5432──▶ [sg db] RDS Postgres 17 + pgvector      │
   │                  │   image from ECR │  secrets at start ◀── Secrets Manager: DB password, API key │
   │ infra/deploy.sh  │                  └── HTTPS ──▶ Bedrock: gpt-oss-20b, Titan Embeddings V2      │
   │  docker push ──▶ ECR       logs ──▶ CloudWatch Logs       budget alarm ($5) ──▶ your email       │
   │  terraform apply └──────────────────────────────────────────────────────────────────────────────┘
```

New: `Dockerfile`; `BedrockEmbedder`, `--embedder`, `--min-recall`; `infra/*.tf` (**you type `network.tf`**);
`infra/check_plan.py`; `infra/deploy.sh`, `ingest.sh`, `app-ip.sh`; three CI jobs.

### 4. How we'll test it

- **Offline tests:** `BedrockEmbedder` against `httpx.MockTransport` (never a real AWS call), the new flags, and the
  policy check on small hand-made plans with 2c's numbers.
- **Locally:** the same image that goes to AWS, run against your Postgres and Ollama.
- **On moto:** validate, plan, apply, plan again (no changes), destroy, for $0; then in CI on every push.
- **Gates:** a policy check refuses unsafe plans; a release gate keeps recall@3 at least 0.70 before CI builds the image.
- **For real (optional):** health check, one question, the logs, destroy, check nothing is left.

### 5. New words (short definitions)

- **IaC / Terraform / provider:** the cloud setup as files you review and re-run / the most used IaC tool / its
  plugin for one cloud. A `resource` is created; a `data` source only reads (the default VPC). **Drift:** someone
  changed the cloud by hand.
- **Image / registry (ECR):** your app plus all it needs, frozen into one file / a store for images.
- **ECS, Fargate, task, service, task definition:** runs containers; AWS supplies the machine; one running copy; keeps
  N copies alive; the recipe (image, CPU, memory, environment, secrets, health check, logs).
- **IAM role / execution role:** permissions something can take on / what ECS may do to start your task.
- **VPC, subnet, security group:** your private network in AWS; a slice of it in one data center; a firewall (2c).
- **RDS, Secrets Manager, Bedrock:** managed databases; a store that hands secrets to allowed services; hosted models
  billed per token (a **Bedrock API key** is a bearer token for it, like an OpenAI key).
- **Release gate / policy as code:** a check that must pass before a build ships / rules about infrastructure,
  checked by a program on every plan.

### 6. Today's Claude Code technique: headless `claude -p`

`claude -p "..."` runs one prompt and prints the answer, with no chat window, so a script can use Claude like any
command-line tool. Text you pipe in becomes part of the prompt:

```bash
terraform show -no-color tfplan | claude -p --permission-mode plan "Review this Terraform plan ..."
```

`--permission-mode plan` keeps it read-only: it can answer, not edit or run anything. You'll use it on the fake plan
(Step 3) and on the real one **before** `apply` (Step 4), next to `check_plan.py`. The difference matters: the policy
check is a fixed list of rules that answers the same every time; the review can notice what nobody wrote a rule for,
and can also be wrong. So the check **blocks**, the review **advises**, you decide. Why not in CI? There it needs
an `ANTHROPIC_API_KEY`, paid per token; on your laptop it uses your Claude plan.

### 7. Safety rules for today

- **Claude never touches the cloud.** It writes files; **you** type `terraform plan/apply/destroy`, `aws ...` and
  `infra/*.sh`. Step 0 adds deny rules for exactly those.
- **No AWS account in Part A.** No credentials on the laptop means no mistake can reach a real account.
- **Part B: budget first, destroy last, every session.** The Bedrock API key goes from the console into a shell
  variable (`read -rs`), then into Secrets Manager: never a file, a commit or a chat with Claude.

### 8. Time

| Part | Steps | Real time (about) |
|---|---|---|
| A (day 1) | 0 get ready, 1 Bedrock embedder + container, 2 Terraform on a fake AWS | 2–2.5 h |
| B (day 2) | 3 gate, policy check, CI, `claude -p`; 4 the real deploy (optional); 5 README, INTERVIEW, PR | 2–2.5 h |

---

## How to use this guide with Claude Code

Every step has **Learn**, **Predict** (write your guess first), **Prompt** (type into Claude Code in **plan mode**,
`Shift+Tab` until you see `⏸ plan mode on`; read the plan and ask "why?"), **You check**, **Done when** and
**Commit**. Python is `py`; inside Claude Code type `!py -m pytest`. Each new Git Bash window needs
`source .venv/Scripts/activate` in the `coursemate` folder. Every `terraform`, `aws`, `docker` and `infra/` command
you type **yourself, in Git Bash**.

---

# Part A (day 1): a container, a recipe, and a fake AWS ($0)

## Step 0 — Get ready: tools, a branch, deny rules (about 25 min)

**Learn.** The branch `aws` starts from a `main` with every CourseMate branch merged. You install Terraform, the AWS
command line and moto, and close the doors Claude must never walk through.

In Git Bash, in `coursemate`. If `gh pr list --state open` still lists `guardrails`, merge it first with
`gh pr merge guardrails --merge --delete-branch`. Then:

```bash
git switch main
git pull
git switch -c aws
winget install --id Hashicorp.Terraform -e
winget install --id Amazon.AWSCLI -e
```

**Close Git Bash, open a new one** (so it finds the new programs), go back to `coursemate`, then:

```bash
terraform version
aws --version
source .venv/Scripts/activate
py -m pip install -e ".[dev]" "moto[server]"
docker compose up -d
py -m pytest -q
aws sts get-caller-identity
```

**What you should see:** `Terraform v1.1x.x` (1.11 or newer), `aws-cli/2.x.x ...`, `310 passed, 1 skipped,
8 deselected` (or close; `0 failed` is what matters), and at the end `Unable to locate credentials`. Good: nothing
on this laptop can reach a real AWS account.

Save **this file** as `GUIDE-aws.md` in `coursemate`, then `claude -n aws`.

**Prompt (plan mode):**
> Read @GUIDE-aws.md (Project overview only). In CLAUDE.md, add GUIDE-aws.md (Dec 3: ship CourseMate to AWS with
> Terraform) to the Plan section, and add to "How to work with me": "Never run terraform plan, apply or destroy,
> aws, or infra/*.sh: I run cloud commands myself. You may run terraform fmt, init and validate." Add to the deny
> list in .claude/settings.json: "Bash(terraform apply:*)", "Bash(terraform destroy:*)", "Bash(terraform plan:*)",
> "Bash(aws:*)", "Bash(infra/deploy.sh:*)", "Bash(infra/ingest.sh:*)", "Read(./infra/terraform.tfvars)",
> "Read(./infra/*.tfstate*)", "Read(~/.aws/**)". Change nothing else.

**You check:** `"deny"` has **18** entries (9 old, 9 new). `~/.aws/` is where your AWS keys will live in Part B.
Restart so the rules load: `/exit`, then `claude --resume aws`.

**Predict:** you ask Claude to run `aws --version`. Harmless, so will it run?

**Prompt (normal mode is fine):**
> Run aws --version and show me the output.

**Done when:** Claude reports it was **denied**. A rule matches the command, not its intent: `aws:*` blocks every
`aws` command, harmless or not.

**Commit:** `Add the AWS guide, deny cloud commands to Claude` (`GUIDE-aws.md`, `CLAUDE.md`, `.claude/settings.json`).

---

## Step 1 — A cloud-ready CourseMate: Bedrock embeddings and a container (about 55 min)

**Learn.** Two things keep CourseMate off AWS. (1) It embeds with Ollama, which won't be there. Titan Text
Embeddings V2 takes **one text per request**: `POST /model/amazon.titan-embed-text-v2:0/invoke` with
`{"inputText": "...", "dimensions": 512, "normalize": true}`, and the reply has `"embedding": [...]`. A new
`--embedder` flag (or `COURSEMATE_EMBEDDER`) picks it. (2) It isn't packaged. A **Dockerfile** is the recipe for an
image that runs the same on your laptop and on AWS.

**Prompt (plan mode):**
> Add BedrockEmbedder to coursemate/embeddings.py as in the Learn paragraph of Step 1 of @GUIDE-aws.md: model default
> amazon.titan-embed-text-v2:0, dim default 512, region from AWS_REGION (default us-west-2), key from
> AWS_BEARER_TOKEN_BEDROCK as "Authorization: Bearer ...", the model id URL-encoded in the path (quote(model,
> safe="")), no prefixes, the same dimension check and LLMError style as OllamaEmbedder. With no key and no http
> client, raise LLMError before any request, saying Bedrock bills every request and --embedder ollama is free. Add a
> global --embedder flag (ollama, bedrock, fake; default COURSEMATE_EMBEDDER, else --provider) by splitting
> make_embedder() out of make_models(), and make main() print "error: ..." and return 1 if making the models raises
> LLMError. Tests, MockTransport only: one request per text with exact path and body, wrong dimension, HTTP 403 shows
> the status, a missing key refuses; in test_cli.py, --embedder bedrock beats --provider fake, and a missing key
> exits 1.

**You check:** the path test expects `/model/amazon.titan-embed-text-v2%3A0/invoke`.

**Predict:** why `%3A`? Which character is it, and what does a `:` usually mean in a URL?

**What you should see** after `!py -m pytest -q`: `316 passed, 1 skipped, 8 deselected` (6 new).

**Prompt (plan mode):**
> Write a Dockerfile and .dockerignore. Dockerfile: python:3.12-slim; PYTHONDONTWRITEBYTECODE=1, PYTHONUNBUFFERED=1,
> PIP_NO_CACHE_DIR=1; WORKDIR /app; copy pyproject.toml and coursemate/, pip install ., then copy notes/sample/ last
> (a changed note mustn't reinstall anything); a non-root user "coursemate"; EXPOSE 8000; a HEALTHCHECK every 30 s
> that opens http://127.0.0.1:8000/api/health with Python's urllib.request (the slim image has no curl);
> ENTRYPOINT ["python", "-m", "coursemate"], CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]. .dockerignore:
> .git, .venv, .env, .claude, caches, *.egg-info, logs, outbox, notebooks, notes/private, notes/attacks, infra,
> tests, evals. Explain each line.

**You check:** `notes/private` and `.env` are in `.dockerignore`: whatever you copy into an image, you publish.

**Predict:** why `--host 0.0.0.0` in the container, when `serve` defaults to `127.0.0.1`?

Build and run it **yourself** (Docker Desktop running; the first build downloads Python, a few minutes):

```bash
docker build -t coursemate:local .
docker images coursemate:local
docker run --rm -p 8000:8000 --network coursemate_default \
  -e DATABASE_URL=postgresql://coursemate:coursemate@db:5432/coursemate \
  -e OLLAMA_URL=http://host.docker.internal:11434 \
  coursemate:local
```

`--network coursemate_default` joins your compose network, where Postgres is called `db` on port 5432 (`5433` is
only the port on your laptop). `host.docker.internal` is Docker Desktop's name for your laptop, where Ollama runs.

**What you should see:** a size of roughly 200–300 MB, then `Uvicorn running on http://0.0.0.0:8000`. In a second
window:

```bash
curl -s http://localhost:8000/api/health
docker ps --format "{{.Image}}  {{.Status}}"
```

`{"status":"ok","provider":"ollama","model":"qwen2.5:3b"}`, and after about 30 s the status ends in `(healthy)`:
Docker ran your HEALTHCHECK. Open http://localhost:8000 and ask "What is the late work policy?": a cited answer from
your existing index. `Ctrl+C` stops it. (`can't connect to Postgres`? Check `docker network ls` for the network
name. Answers fail? Is Ollama running?)

**Done when:** healthy, the page answers, tests and ruff pass.

**Commit:** `Bedrock embedder and a container image`.

---

## Step 2 — The whole AWS setup in Terraform, on a fake AWS (about 60 min)

**Learn.** Everything in the big box of section 3 becomes a block in `infra/`. Three Terraform words: `variable` (an
input, like a parameter), `resource "type" "name"` (something to create; others refer to it as
`type.name.attribute`), `output` (a value printed after apply, like a return value). What goes where:

| File | What's in it |
|---|---|
| `versions.tf` | Terraform >= 1.11, `hashicorp/aws ~> 6.0`, region from a variable, tags `Project` and `ManagedBy` on everything |
| `variables.tf` | `region` (us-west-2), `project` (coursemate), `my_ip_cidr` (required, must end in `/32`), `budget_email` (default null), `budget_usd` (5), `image_tag` (latest), `chat_model` (`openai.gpt-oss-20b-1:0`) |
| `network.tf` | **you type it**: the default VPC and subnets, security groups `app` and `db` (2c) |
| `database.tf` | subnet group; Postgres 17, `db.t4g.micro`, 20 GB gp3, `manage_master_user_password = true`, not public, no backups, no final snapshot |
| `secrets.tf` | an **empty** secret `coursemate/bedrock-api-key` (`deploy.sh` puts the key in, so it never enters Terraform) |
| `ecr.tf` | repository `coursemate`, `force_delete`, scan on push, keep the last 3 images |
| `ecs.tf` | cluster; log group (1-day retention); execution role (the AWS-managed ECS policy + read exactly our two secrets); task definition; service with a public IP |
| `budget.tf` | a monthly $5 cost budget, emails at 80% actual and 100% forecast; `count = 0` when `budget_email` is null |
| `outputs.tf` | `ecr_repository_url`, `cluster`, `service`, `task_definition`, `subnets`, `app_security_group`, `db_address`, `log_group` |

The task definition is the heart: 256 CPU units (a quarter vCPU), 512 MB, X86_64, the command `serve --host 0.0.0.0
--port 8000 --llm openai`, the Dockerfile's health check, `awslogs`, and these settings:

```text
 environment  COURSEMATE_EMBEDDER=bedrock  COURSEMATE_EMBED_MODEL=amazon.titan-embed-text-v2:0  COURSEMATE_EMBED_DIM=512
              COURSEMATE_CHAT_MODEL=<chat_model>  OPENAI_BASE_URL=https://bedrock-runtime.<region>.amazonaws.com/openai/v1
              AWS_REGION  DATABASE_URL=postgresql://  PGHOST PGPORT PGDATABASE PGUSER (from the database)  PGSSLMODE=require
 secrets      PGPASSWORD = the RDS secret's "password" key;  OPENAI_API_KEY and AWS_BEARER_TOKEN_BEDROCK = our secret
```

`DATABASE_URL=postgresql://` is an **empty** connection string: Postgres's client library fills in what's missing
from the `PG*` variables. That's how the password reaches the app without ever being written into a URL. The
`secrets` list holds only **where** each secret is (an ARN); ECS fetches the values when the task starts.

**Prompt (plan mode):**
> Write the Terraform for CourseMate in infra/, every file in the table in Step 2 of @GUIDE-aws.md except
> network.tf (I'll type it), with the task definition exactly as described there, plus terraform.tfvars.example
> (my_ip_cidr, budget_email). Add to .gitignore under infra/: .terraform/, *.tfstate, *.tfstate.*, terraform.tfvars,
> tfplan, plan.json (keep .terraform.lock.hcl tracked). A comment on every block: what it is and why. Run only
> terraform fmt.

**You check:** in `ecs.tf`, the container gets **no** IAM role of its own: it can call Bedrock with its key and
nothing else in AWS. The execution role can read **two** secret ARNs, not `*`.

Now **type `infra/network.tf` yourself** (keep the comments):

```hcl
# The network: AWS's default VPC, plus two firewalls (security groups).
# No NAT gateway and no load balancer: those cost money every hour, even when idle.

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# The app: only your laptop may open port 8000. The app may call out (Bedrock, ECR, logs).
resource "aws_security_group" "app" {
  name        = "${var.project}-app"
  description = "CourseMate API: port 8000 from my IP only"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "CourseMate API from my laptop"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = [var.my_ip_cidr]
  }

  egress {
    description = "Calls out to Bedrock, ECR and CloudWatch"
    from_port   = 0
    to_port     = 0
    protocol    = "-1" # every protocol, every port
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# The database: only the app's security group may connect, on 5432. No address range at all.
resource "aws_security_group" "db" {
  name        = "${var.project}-db"
  description = "Postgres: port 5432 from the app only"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Postgres from the CourseMate app"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }
}
```

**Predict:** `db` has no `egress` block. Can the app still get its query results back? (Hint: security groups are
**stateful**: the reply to a connection that was let in always gets out.)

Start the fake AWS in a **second** Git Bash window and leave it running. The setting makes moto know AWS's own
managed policies, like the ECS one in `ecs.tf`:

```bash
cd coursemate && source .venv/Scripts/activate
MOTO_IAM_LOAD_MANAGED_POLICIES=true moto_server -p 4566
```

**What you should see:** `Running on http://127.0.0.1:4566`. In your first window:

```bash
cd infra
export AWS_ENDPOINT_URL=http://localhost:4566 AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_REGION=us-west-2
export TF_VAR_my_ip_cidr=203.0.113.7/32
terraform init
terraform validate
```

`TF_VAR_name=value` gives a variable its value from the shell; the `test` keys are moto's. **What you should see:** `Terraform has been successfully initialized!` (it downloaded the AWS provider and wrote
`.terraform.lock.hcl`, which pins the provider's exact version: commit it) and `Success! The configuration is
valid.`

**Predict:** you have 15 `resource` blocks (count them). How many will the plan add? (Look at `budget.tf`, and at
which variable you did **not** set.)

```bash
terraform plan -out=tfplan
```

**What you should see:** a long list of `+` blocks ending in `Plan: 14 to add, 0 to change, 0 to destroy.` The
budget has `count = 0` with no email (moto can't send budget emails anyway; Step 3's policy check will complain about
exactly this). Find in the output: your two security groups, and `(known after apply)` on
`aws_db_instance.db.address`. Now create it all:

```bash
terraform apply tfplan
terraform state list
terraform output
```

**What you should see:** after a minute or two, `Apply complete! Resources: 14 added, 0 changed, 0 destroyed.`;
`state list` prints 18 lines (14 resources plus 4 `data` sources); the outputs include `cluster = "coursemate"` and
`ecr_repository_url = "123456789012.dkr.ecr.us-west-2.amazonaws.com/coursemate"` (moto's made-up account). The moto
window shows every API call: that's what Terraform does to real AWS, call by call.

**Predict:** you plan again right now. What does it say?

```bash
terraform plan
```

**What you should see:** `No changes. Your infrastructure matches the configuration.`

**Break it on purpose** (Level up 2): in `network.tf`, change the app's `to_port = 8000` to `8001` and plan again.
**What you should see:** `# aws_security_group.app will be updated in-place`, `- to_port = 8000`, `+ to_port = 8001`,
`Plan: 0 to add, 1 to change, 0 to destroy.` That's 2a's table, for real. Change it back; plan says `No changes`.

Finally, the last command of every session:

```bash
terraform destroy -auto-approve
terraform state list
```

**What you should see:** `Destroy complete! Resources: 14 destroyed.` and an empty list. Stop moto with `Ctrl+C`.

**Done when:** plan, apply, a second plan with no changes, the break-it, destroy. `git status` shows
`.terraform.lock.hcl` but **no** `terraform.tfstate`, `.terraform/` or `tfplan`.

**Commit:** `Terraform for AWS, tested on moto (network.tf by hand)`.

**Stop here. Part A is done when** the container runs locally with a healthy status, and the whole AWS setup is
planned, applied and destroyed on moto, committed on `aws`, for $0. Ask Claude for a three-line "where we are" note.

---

# Part B (day 2): gates, a reviewer, and (optionally) the real AWS

Re-read the overview and answer **Check your understanding** first. Then `claude --resume aws`, and start with:
"Check git status and the last commits against your note."

## Step 3 — A release gate, a policy check, CI, and a headless review (about 50 min)

**Learn.** Three checks guard a release, each for a different failure:

1. **Release gate (quality):** `eval-retrieval --min-recall 0.70` exits 1 if vector recall@3 drops below 0.70. On
   paper: the golden set has 25 questions; with the fake embedder 19 are found in the top 3, 19/25 = **0.76**,
   passes. A change that loses 2 more gives 17/25 = **0.68**, fails, and CI never builds the image. (In CI it uses
   the fake embedder, so it guards the retrieval *code*; before a real release you'd run it on the real model too.)
2. **Policy check (safety):** `check_plan.py` reads the plan as JSON and refuses: Postgres open to an address range,
   anything open to `0.0.0.0/0`, a public database, or no budget (or one above $10). Its tests use 2c's numbers.
3. **The review (judgment):** `claude -p` reads the same plan and says what worries it. It advises; it blocks nothing.

**Prompt (plan mode):**
> Following Step 3 of @GUIDE-aws.md: (1) add --min-recall R to eval-retrieval: after the table, if vector recall@3
> < R print "GATE FAILED: vector recall@3 0.76 < 0.80" (real numbers) to stderr and return 1, else print "gate
> passed: vector recall@3 0.76 >= 0.70"; one test with 0.70 and 0.80 on notes/sample. (2) infra/check_plan.py with
> check_plan(plan) -> list[str] and a main() that prints "POLICY FAILED: <problem>" per problem or "policy ok: no open
> database, nothing open to the internet, budget alarm present", exit 1 or 0; skip resources being deleted.
> tests/test_check_plan.py (import the file with importlib) with small plans using 203.0.113.7/32, ports 8000 and
> 5432: the good plan passes, each rule fails alone. (3) CI: a release gate step at the end of the test job; an
> "infra" job (setup-python, hashicorp/setup-terraform@v3 with terraform_wrapper false, pip install moto[server],
> MOTO_IAM_LOAD_MANAGED_POLICIES=true moto_server in the background, fmt -check, init, validate, plan with
> TF_VAR_my_ip_cidr and TF_VAR_budget_email set, show -json, check_plan.py); an "image" job that needs both and runs
> docker build.

**What you should see** after `!py -m pytest -q`: `322 passed, 1 skipped, 8 deselected`. Then yourself:

```bash
py -m coursemate --provider fake eval-retrieval notes/sample evals/retrieval_golden.jsonl --min-recall 0.70 | tail -1
py -m coursemate --provider fake eval-retrieval notes/sample evals/retrieval_golden.jsonl --min-recall 0.80 > /dev/null; echo "exit $?"
```

**What you should see:** `gate passed: vector recall@3 0.76 >= 0.70`, then `GATE FAILED: vector recall@3 0.76 <
0.80` and `exit 1`.

**Predict:** the policy check on yesterday's moto plan (no budget email). Pass or fail? Which line?

Start moto again (second window, same command as Step 2). In the first window, in `infra`, with the Step 2 exports:

```bash
terraform plan -out=tfplan > /dev/null
terraform show -json tfplan > plan.json
py check_plan.py plan.json
export TF_VAR_budget_email=you@example.com
terraform plan -out=tfplan | grep "Plan:"
terraform show -json tfplan > plan.json
py check_plan.py plan.json
```

**What you should see:** `POLICY FAILED: no aws_budgets_budget: every deploy needs a cost alarm`, then
`Plan: 15 to add, 0 to change, 0 to destroy.` and `policy ok: ...`. Plan only: don't **apply** with the email on moto
(moto can't read budget emails back, and apply hangs). **Break it on purpose:** change
`cidr_blocks = [var.my_ip_cidr]` in `network.tf` to `["0.0.0.0/0"]`, plan, show, check: `POLICY FAILED:
aws_security_group.app: ingress is open to the whole internet`. Put it back, then `unset TF_VAR_budget_email`.

Now the reviewer. Check `echo "${ANTHROPIC_API_KEY:-unset}"` says `unset` (so it uses your plan, not paid API
calls; Level up 19), then:

```bash
terraform show -no-color tfplan | claude -p --permission-mode plan "You review Terraform plans for a small AWS lab.
List, most important first: security problems, anything that costs money every hour, anything replaced or destroyed.
At most 10 bullets; write 'nothing found' for an empty category." > ../evals/runs/plan-review-moto.md
cat ../evals/runs/plan-review-moto.md
```

**Predict:** will it mention the task's public IP, the `0.0.0.0/0` egress, or the missing HTTPS?

**You check:** mark each bullet in the file: **real** (you'd change it in production), **known** (a lab choice the
README will state), or **wrong**. A reviewer you haven't graded is one you can't trust (Level up 9).

Push and watch CI:

```bash
git add -A && git commit -m "Release gate, plan policy check, CI infra and image jobs"
git push -u origin aws
gh run watch
```

**Done when:** all three jobs (`test`, `infra`, `image`) are green. The `infra` job ran your Terraform on moto on
GitHub's machine, with no AWS account.

**Commit:** done above (it includes `plan-review-moto.md` with your marks).

---

## Step 4 — The real AWS: deploy, ask, destroy (about 75 min; **optional: skip if you're over time**)

**Learn.** Same files, real endpoint. The order is the safety: **an account-wide alarm first**, then keys, then a
reviewed plan, then `deploy.sh` (it asks for your `yes`), one question, then **destroy**. Use a **new Git Bash
window**, so no moto variable is left.

**4a. The account (about 20 min).** At aws.amazon.com/free, create an account and choose the **Free plan** (it asks
for a card; the Free plan can't charge it). Then, in the console:

1. Turn on **MFA** for the root user (account menu → Security credentials).
2. **Billing and Cost Management → Budgets → Create budget → Zero spend budget**, your email. This one stays when
   Terraform's $5 budget is destroyed.
3. Top right, region **US West (Oregon) us-west-2**.
4. **IAM → Users → Create user** `rawad-cli`, attach `AdministratorAccess` (fine for a personal lab; a team would
   give less). Open it → **Security credentials → Create access key → Command Line Interface**. Copy both values.

```bash
aws configure
aws sts get-caller-identity
```

Answer with the two keys, `us-west-2`, `json`. **What you should see:** your 12-digit account number and
`user/rawad-cli`. The keys now live in `~/.aws/credentials`, which Claude can't read (Step 0).

**4b. Bedrock (about 10 min).** Console → **Amazon Bedrock** (still Oregon) → **API keys** → generate a
**long-term** key, expiry **30 days**. Copy it, then in Git Bash (paste; nothing shows; Enter):

```bash
read -rs BEDROCK_API_KEY; export BEDROCK_API_KEY
curl -s https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1/chat/completions \
  -H "Authorization: Bearer $BEDROCK_API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "openai.gpt-oss-20b-1:0", "messages": [{"role": "user", "content": "Say hi in 3 words."}]}'
```

**What you should see:** JSON with `"choices"` and a short greeting (cost: a hundredth of a cent). An access error
means the model isn't enabled yet: Bedrock → **Model catalog** → gpt-oss-20b, and enable it or accept its terms; do
the same for **Titan Text Embeddings V2**.

**4c. Plan and review (about 10 min).** In `infra`:

```bash
echo "${AWS_ENDPOINT_URL:-not set}"
cp terraform.tfvars.example terraform.tfvars
curl -s https://checkip.amazonaws.com
```

`not set` is what you want (real AWS). Edit `terraform.tfvars`: your IP from the last line plus `/32`, and your
email. Then:

```bash
terraform plan -out=tfplan | grep "Plan:"
terraform show -json tfplan > plan.json && py check_plan.py plan.json
terraform show -no-color tfplan | claude -p --permission-mode plan "<the same prompt as Step 3>" > ../evals/runs/plan-review-aws.md
```

**What you should see:** `Plan: 15 to add, 0 to change, 0 to destroy.` and `policy ok: ...`. Mark the review as in
Step 3. Does anything differ from the moto review?

**4d. Deploy (about 20 min, mostly waiting).** From `coursemate`:

```bash
infra/deploy.sh
```

**What you should see:** `== 1/4` creates the budget, the registry and the empty secret, and puts your key in it
(Terraform warns that `-target` is for exceptional cases: this is one, because the image and the key must exist
before the service can start them); `== 2/4` builds and pushes the image; `== 3/4` plans, prints `policy ok`, and
asks `Apply this plan? Type yes:`. Type `yes`. The database takes 5–10 minutes. `== 4/4` waits for the task, then
prints `{"status":"ok","provider":"openai","model":"openai.gpt-oss-20b-1:0"}` and
`CourseMate is up: http://<ip>:8000`.

**4e. Load the notes, ask, poke (about 15 min).**

```bash
infra/ingest.sh
MSYS_NO_PATHCONV=1 aws logs tail /ecs/coursemate --since 10m | grep -E "ingested|rror"
```

**What you should see:** `exit code: 0`, and in the logs `ingested 8 files, 34 chunks` (the same notes, embedded by
Titan this time). `MSYS_NO_PATHCONV=1` stops Git Bash from turning `/ecs/...` into a Windows path.

Open `http://<ip>:8000` in your browser and ask "What is the late work policy?". A cited answer, from AWS.

**Predict:** the same URL on your phone, on cellular data. And `curl -m 5 telnet://<db_address>:5432` from your
laptop (`terraform -chdir=infra output -raw db_address`). Which packets from 2c are these?

**What you should see:** both time out. The phone is packet 2 (not your `/32`); the database is packet 4 (no rule
names any address, and its address is private). Add one line about it at the end of `plan-review-aws.md`.

If the page answers "I don't know" to everything, or the logs show an `HTTP 400` from Bedrock, ask Claude to read the
log lines you paste (never the key) and explain them; CourseMate's `openai` client was tested against OpenAI's format,
and Bedrock's compatible endpoint may reject a field. Destroy first, fix tomorrow.

**4f. Destroy (about 10 min).** Always, even if something failed:

```bash
cd infra && terraform destroy
aws resourcegroupstaggingapi get-resources --tag-filters Key=Project,Values=coursemate --query 'ResourceTagMappingList[].ResourceARN'
```

Type `yes`. **What you should see:** `Destroy complete! Resources: 15 destroyed.` (the database takes a few minutes),
then `[]`, or a few ARNs that disappear within the hour (the tag index lags). **Tomorrow morning:** Billing → Bills:
a few cents, paid by credits. Keep the account and the key for the AWS certification track.

**Done when:** a cited answer came from AWS, both pokes timed out, everything is destroyed.

**Commit:** `First real deploy on AWS: review and notes` (`evals/runs/plan-review-aws.md`; never `terraform.tfvars`:
check `git status` first).

---

## Step 5 — README, INTERVIEW, and the pull request (about 30 min)

**Prompt (plan mode):**
> Finish the AWS work as in Step 5 of @GUIDE-aws.md. (1) README: a "Deploy to AWS" section: the diagram from section
> 3, what runs where (table 2b), the cost table (2d), how to run it on moto ($0) and for real (Step 4 commands,
> destroy last), the three checks (release gate, policy check, headless review), and known limitations: a public IP
> with no HTTPS and no load balancer, one task and one database in one zone, a long-term Bedrock API key instead of a
> task role, local Terraform state, the review is manual (claude -p needs a paid API key in CI), moto can't run
> containers. (2) INTERVIEW.md: a "Shipping to AWS (Dec 3)" section with model answers to the five questions in Step
> 5 of the guide. Show me each change before you write it.

The five interview questions:

1. Walk me through how CourseMate runs on AWS, from a browser request to an answer.
2. Why Terraform instead of the console? What is the state file, and what goes wrong when two people apply at once?
3. How do the database password and the Bedrock key reach the app without being in the code, the image, the plan or
   the state?
4. What does it cost, how did you keep it cheap, and what would you change for production? (Expected: HTTPS behind a
   load balancer, private subnets with VPC endpoints, Multi-AZ RDS, auto scaling, a task role instead of a key,
   remote state with locking.)
5. **LLM system design:** design the production deployment of a course assistant for 10,000 students at a
   university. (Expected: SSO login and HTTPS at a load balancer; ECS auto scaling on latency; RDS Multi-AZ with
   pgvector, or a managed vector store at larger scale; Bedrock with per-user rate limits and a budget; a response
   cache; an eval gate and a canary release in CI; tracing for cost and latency; guardrails; no student data in
   prompts or logs; everything in Terraform.)

**You check:** read the answers aloud once and change any sentence you wouldn't say yourself.

**Done when:** tests and ruff pass, then:

```bash
git push
gh pr create --base main --fill
gh pr checks --watch
```

ends with `pass`. Merge it.

**Commit:** `Document the AWS deploy: README and interview questions` (before the push).

---

## Check your understanding (for the reading day)

Answer in your own words first, then open the answer.

1. `terraform plan` says `-/+ aws_db_instance.db (must be replaced)`. What happens if you apply, and what do you do?
   <details><summary>Answer</summary>Terraform deletes the database and creates a new, empty one: every chunk is gone
   (here you'd re-run ingest; in production it's data loss). Find the attribute marked "forces replacement" and
   change the files so it doesn't, or plan a migration. That's why every apply here goes through a plan you
   read.</details>
2. On paper: (a) `203.0.113.7` to the app on 8000, (b) `203.0.113.8` to the app on 8000, (c) the app to the database
   on 5432, (d) `203.0.113.7` to the database on 5432. Allowed or dropped?
   <details><summary>Answer</summary>(a) allowed: inside `203.0.113.7/32`. (b) dropped: a /32 is exactly one address,
   and .8 isn't it. (c) allowed: the db group lets in group `app`. (d) dropped: the db group names no address at all,
   and the database has no public address.</details>
3. Part A ran the whole setup on moto and every check passed. What did that prove, and what didn't it?
   <details><summary>Answer</summary>It proved the recipe is complete and consistent: valid syntax, every reference
   resolves, every resource and permission is there, apply and destroy run in the right order. It didn't prove the
   container starts, the database accepts the connection, the secrets resolve or Bedrock answers: moto records those
   resources without running them. Only the real deploy (or an emulator that runs real containers) shows
   that.</details>
4. Trace the Bedrock key from the console to the running app. Where is it never?
   <details><summary>Answer</summary>Console → `read -rs` into a shell variable → `deploy.sh` puts it into the Secrets
   Manager secret with the AWS CLI → when a task starts, ECS (with the execution role) reads it and sets
   `OPENAI_API_KEY` and `AWS_BEARER_TOKEN_BEDROCK` inside the container. It's never in a file, a commit, the image,
   the task definition, the plan or the state, and never in Claude's context.</details>
5. The policy check and the `claude -p` review both read the plan. Why keep both, and why does only one block?
   <details><summary>Answer</summary>The check is a fixed, tested list of rules: same answer every time, so it's safe
   to block on, but it only knows what someone wrote down. The review can notice what nobody wrote a rule for (no
   HTTPS, a public IP), but it's a model: it can miss things or invent them. So the rules block, the review advises,
   a person decides, and a review finding you agree with becomes a new rule.</details>
6. You forgot to destroy. After 30 days, roughly what has it cost, and what stopped it?
   <details><summary>Answer</summary>About $0.037 an hour × 730 hours ≈ $27, from your credits. Nothing stopped it:
   the budget alarms only sent emails (the zero-spend alert on day 1, 80% of $5 after about 4.5 days). Only
   `terraform destroy` stops the meter; on the Free plan the account itself closes when the credits run
   out.</details>
7. Why does the release gate in CI use the fake embedder, and what would a real release add?
   <details><summary>Answer</summary>CI must be free, fast and the same every run; a real embedding model costs money
   or needs Ollama. The fake embedder still catches regressions in the retrieval code (chunking, ranking, the golden
   set). A real release would also run the eval on the real models, compare with the last release's saved run, and
   deploy to a small canary first.</details>

---

## When you're done

Tell the roadmap chat **"done"**. It will review the PR, run the tests and tick this row.

## Level up

**Script Claude with `claude -p` as a second reader, never as the gate.** Pipe in what you're about to make
irreversible (a Terraform plan, a migration, a release diff) with `--permission-mode plan` so it can only read and
answer, save the review to a file, and mark every point real, known or wrong. Keep the blocking in code (policy
checks, evals, tests) that answers the same every time, and turn each real finding into a new rule. Same for the
cloud: **Claude writes the files, you run the commands that change the world.** Deny `terraform apply`, `destroy`
and `aws` to Claude, keep cloud keys where it can't read them, budget first, destroy last.
