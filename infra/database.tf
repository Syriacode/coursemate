# Which subnets the database may live in. RDS requires at least two data centers to choose from.
resource "aws_db_subnet_group" "db" {
  name       = "${var.project}-db"
  subnet_ids = data.aws_subnets.default.ids
}

# Postgres 17 (pgvector is built in), at the smallest size. Lab settings: destroying it loses the data.
resource "aws_db_instance" "db" {
  identifier        = "${var.project}-db"
  engine            = "postgres"
  engine_version    = "17"
  instance_class    = "db.t4g.micro"
  allocated_storage = 20
  storage_type      = "gp3"

  db_name  = "coursemate"
  username = "coursemate"
  # RDS makes the password and keeps it in Secrets Manager, so nobody types or sees it.
  manage_master_user_password = true

  # Private: no public address, and only the "db" firewall's rules apply.
  db_subnet_group_name   = aws_db_subnet_group.db.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false
  multi_az               = false

  # No backups or final snapshot, so destroy leaves nothing that still costs money.
  backup_retention_period = 0
  skip_final_snapshot     = true
  deletion_protection     = false
}
