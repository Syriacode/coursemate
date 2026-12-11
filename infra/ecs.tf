# The cluster: a named place for ECS to run tasks in.
resource "aws_ecs_cluster" "main" {
  name = var.project
}

# Where the container's output goes. One day of logs is enough for a lab.
resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${var.project}"
  retention_in_days = 1
}

# Who may use the execution role: only the ECS tasks service. (A data block creates nothing.)
data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# The execution role: what ECS may do to START the task. The running app doesn't get it.
resource "aws_iam_role" "execution" {
  name               = "${var.project}-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

# AWS's ready-made permissions to pull the image and write logs.
resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Permission to read exactly our two secrets, and no others.
data "aws_iam_policy_document" "read_secrets" {
  statement {
    actions = ["secretsmanager:GetSecretValue"]
    resources = [
      aws_db_instance.db.master_user_secret[0].secret_arn,
      aws_secretsmanager_secret.bedrock_api_key.arn,
    ]
  }
}

# Attach that permission to the execution role.
resource "aws_iam_role_policy" "read_secrets" {
  name   = "${var.project}-read-secrets"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.read_secrets.json
}

# The recipe for one running copy. There is no task_role_arn on purpose: the container has no AWS
# permissions of its own, and reaches Bedrock only with its API key.
resource "aws_ecs_task_definition" "app" {
  family                   = var.project
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "256" # a quarter of a vCPU
  memory                   = "512" # MB
  execution_role_arn       = aws_iam_role.execution.arn

  # Must match the image, which is built for x86_64.
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([{
    name      = var.project
    image     = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"
    essential = true

    # Replaces the Dockerfile's CMD; the ENTRYPOINT (python -m coursemate) stays.
    command = ["serve", "--host", "0.0.0.0", "--port", "8000", "--llm", "openai"]

    portMappings = [{ containerPort = 8000, protocol = "tcp" }]

    # ECS ignores the Dockerfile's HEALTHCHECK, so the same check is written again here.
    healthCheck = {
      command = [
        "CMD", "python", "-c",
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)",
      ]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 20
    }

    # Send the output to CloudWatch Logs.
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.app.name
        "awslogs-region"        = var.region
        "awslogs-stream-prefix" = "app"
      }
    }

    # Plain settings. DATABASE_URL is an empty connection string: the Postgres library fills in
    # the rest from the PG* variables.
    environment = [
      { name = "COURSEMATE_EMBEDDER", value = "bedrock" },
      { name = "COURSEMATE_EMBED_MODEL", value = "amazon.titan-embed-text-v2:0" },
      { name = "COURSEMATE_EMBED_DIM", value = "512" },
      { name = "COURSEMATE_CHAT_MODEL", value = var.chat_model },
      { name = "OPENAI_BASE_URL", value = "https://bedrock-runtime.${var.region}.amazonaws.com/openai/v1" },
      { name = "AWS_REGION", value = var.region },
      { name = "DATABASE_URL", value = "postgresql://" },
      { name = "PGHOST", value = aws_db_instance.db.address },
      { name = "PGPORT", value = tostring(aws_db_instance.db.port) },
      { name = "PGDATABASE", value = aws_db_instance.db.db_name },
      { name = "PGUSER", value = aws_db_instance.db.username },
      { name = "PGSSLMODE", value = "require" },
    ]

    # Only WHERE each secret is. ECS fetches the values when the task starts.
    # ":password::" picks the "password" field inside the RDS secret.
    secrets = [
      { name = "PGPASSWORD", valueFrom = "${aws_db_instance.db.master_user_secret[0].secret_arn}:password::" },
      { name = "OPENAI_API_KEY", valueFrom = aws_secretsmanager_secret.bedrock_api_key.arn },
      { name = "AWS_BEARER_TOKEN_BEDROCK", valueFrom = aws_secretsmanager_secret.bedrock_api_key.arn },
    ]
  }])
}

# The service keeps one copy of the task running, and replaces it if it fails.
resource "aws_ecs_service" "app" {
  name            = var.project
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.app.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  # A public IP instead of a NAT gateway or load balancer: cheap for a lab, not for production.
  network_configuration {
    subnets          = data.aws_subnets.default.ids
    security_groups  = [aws_security_group.app.id]
    assign_public_ip = true
  }

  # The task can't start without permission to read its secrets, so grant that first.
  depends_on = [
    aws_iam_role_policy.read_secrets,
    aws_iam_role_policy_attachment.execution,
  ]
}
