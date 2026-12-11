# Where deploy.sh pushes the image.
output "ecr_repository_url" {
  value = aws_ecr_repository.app.repository_url
}

# The cluster name, needed to ask ECS about tasks.
output "cluster" {
  value = aws_ecs_cluster.main.name
}

# The service name, to wait for the app to be running.
output "service" {
  value = aws_ecs_service.app.name
}

# The recipe's ARN, so ingest.sh can run a one-off task from it.
output "task_definition" {
  value = aws_ecs_task_definition.app.arn
}

# Where a one-off task can be placed.
output "subnets" {
  value = data.aws_subnets.default.ids
}

# The firewall a one-off task must wear to reach the database.
output "app_security_group" {
  value = aws_security_group.app.id
}

# The database's private address, for the "you can't reach it" test.
output "db_address" {
  value = aws_db_instance.db.address
}

# Where to read the logs.
output "log_group" {
  value = aws_cloudwatch_log_group.app.name
}
