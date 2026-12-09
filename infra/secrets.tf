# An empty box for the Bedrock API key. deploy.sh puts the value in with the AWS CLI, so the key never
# appears in these files, the plan or the state.
resource "aws_secretsmanager_secret" "bedrock_api_key" {
  name        = "${var.project}/bedrock-api-key"
  description = "Bedrock API key for CourseMate"

  # Delete at once on destroy. Otherwise the name stays taken for days and the next apply fails.
  recovery_window_in_days = 0
}
