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