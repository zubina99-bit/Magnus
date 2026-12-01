terraform {

  required_version = ">= 1.10, < 2.0"
  required_providers {
    aws = {
      source = "hashicorp/aws", version = "~> 6.0"
    }
  }

}
provider "aws" {
  region = var.region
}
variable "region" {
  type = string
}
variable "state_bucket_name" {
  type = string
}
resource "aws_s3_bucket" "state" {

  bucket = var.state_bucket_name
  lifecycle {
    prevent_destroy = true
  }

}
resource "aws_s3_bucket_versioning" "state" {

  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }

}
resource "aws_s3_bucket_server_side_encryption_configuration" "state" {

  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }

}
resource "aws_s3_bucket_public_access_block" "state" {

  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true

}
resource "aws_s3_bucket_policy" "state_tls" {

  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [{

      Sid      = "DenyInsecureTransport", Effect = "Deny", Principal = "*", Action = "s3:*",
      Resource = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"],
      Condition = {
        Bool = {
          "aws:SecureTransport" = "false"
        }
      }

    }]
  })

}
output "state_bucket" {
  value = aws_s3_bucket.state.id
}
variable "budget_email" {
  type        = string
  description = "Address that receives AWS Budgets alerts. Required; must be confirmed."
}
variable "monthly_budget_usd" {
  type        = number
  default     = 20
  description = "Monthly total cost budget in USD."
  validation {
    condition     = var.monthly_budget_usd > 0
    error_message = "Monthly budget must be greater than zero."
  }
}
resource "aws_budgets_budget" "monthly" {

  name         = "monthly-total-cost"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  notification {
    comparison_operator        = "GREATER_THAN"
    notification_type          = "ACTUAL"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = [var.budget_email]
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    notification_type          = "FORECASTED"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = [var.budget_email]
  }

}
