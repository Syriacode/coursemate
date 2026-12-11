# The AWS region. Oregon is close to Phoenix.
variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-west-2"
}

# The name used for resources and tags, written once.
variable "project" {
  description = "Project name, used in resource names"
  type        = string
  default     = "coursemate"
}

# Your laptop's public address, the only one allowed to reach the app. No default: you must choose it.
variable "my_ip_cidr" {
  description = "Your public IP followed by /32"
  type        = string

  # Refuse a range: /32 means exactly one address.
  validation {
    condition     = can(cidrhost(var.my_ip_cidr, 0)) && endswith(var.my_ip_cidr, "/32")
    error_message = "my_ip_cidr must be one address ending in /32, for example 203.0.113.7/32."
  }
}

# Where budget alerts go. null means no budget is created (used on moto).
variable "budget_email" {
  description = "Email for budget alerts"
  type        = string
  default     = null
}

# The monthly amount the alerts are measured against.
variable "budget_usd" {
  description = "Monthly budget in US dollars"
  type        = number
  default     = 5
}

# Which image in the registry the task runs.
variable "image_tag" {
  description = "Image tag to run"
  type        = string
  default     = "latest"
}

# The Bedrock model that writes the answers.
variable "chat_model" {
  description = "Bedrock chat model id"
  type        = string
  default     = "openai.gpt-oss-20b-1:0"
}
