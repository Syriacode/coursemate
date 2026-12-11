# The private registry that holds the CourseMate image.
resource "aws_ecr_repository" "app" {
  name                 = var.project
  image_tag_mutability = "MUTABLE" # "latest" is pushed again on every deploy
  force_delete         = true      # destroy works even with images inside

  # Check each pushed image for known vulnerabilities.
  image_scanning_configuration {
    scan_on_push = true
  }
}

# Keep only the last 3 images, so old ones don't pile up and cost money.
resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 3 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 3
      }
      action = { type = "expire" }
    }]
  })
}
