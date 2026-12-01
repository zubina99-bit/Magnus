data "aws_caller_identity" "current" {

}
data "aws_iam_openid_connect_provider" "github" {

  url = "https://token.actions.githubusercontent.com"

}
variable "github_oidc_subject_prefix" {

  type        = string
  default     = "zubina99-bit@322614379/Magnus@1478187602"
  description = "Immutable OIDC subject prefix for this repository's tokens."

}
variable "name" {

  type    = string
  default = "magnus-dev"

}
locals {

  # Keep GitHub Actions away from application data, secrets and the state
  # bucket itself even where the managed policies are broad.
  app_buckets_pattern = "arn:aws:s3:::${var.name}-*-${data.aws_caller_identity.current.account_id}-${var.region}/*"
  github_roles = [
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.name}-github-tf-plan",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.name}-github-tf-apply",
  ]

}
resource "aws_iam_role" "github_tf_plan" {

  name                 = "${var.name}-github-tf-plan"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17", Statement = [{
      Effect    = "Allow"
      Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = [
            "repo:${var.github_oidc_subject_prefix}:pull_request",
            "repo:${var.github_oidc_subject_prefix}:ref:refs/heads/main",
          ]
        }
      }
    }]
  })

}
resource "aws_iam_role_policy_attachment" "github_tf_plan_ro" {

  role       = aws_iam_role.github_tf_plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"

}
resource "aws_iam_role_policy" "github_tf_plan" {

  role = aws_iam_role.github_tf_plan.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      {
        Effect = "Allow"
        Action = ["s3:GetObject"]
        Resource = [
          "${aws_s3_bucket.state.arn}/planner/dev/terraform.tfstate",
          "${aws_s3_bucket.state.arn}/planner/dev/terraform.tfstate.tflock",
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.state.arn}/planner/dev/terraform.tfstate.tflock"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.state.arn
      },
      {
        Effect   = "Deny"
        Action   = ["s3:GetObject"]
        Resource = local.app_buckets_pattern
      },
      {
        Effect   = "Deny"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = "*"
      },
      {
        Effect = "Deny"
        Action = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
        # Account-owned parameters only; public AWS parameters (AMI ids) stay readable.
        Resource = "arn:aws:ssm:*:${data.aws_caller_identity.current.account_id}:parameter/*"
      },
      {
        Effect   = "Deny"
        Action   = ["rds-db:connect"]
        Resource = "*"
      },
      {
        Effect   = "Deny"
        Action   = ["kms:Decrypt"]
        Resource = "*"
      }
    ]
  })

}
resource "aws_iam_role" "github_tf_apply" {

  name                 = "${var.name}-github-tf-apply"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17", Statement = [{
      Effect    = "Allow"
      Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "repo:${var.github_oidc_subject_prefix}:environment:infra"
        }
      }
    }]
  })

}
resource "aws_iam_role_policy_attachment" "github_tf_apply_admin" {

  role       = aws_iam_role.github_tf_apply.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"

}
resource "aws_iam_role_policy" "github_tf_apply" {

  role = aws_iam_role.github_tf_apply.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      {
        Effect = "Deny"
        Action = [
          "iam:CreateUser", "iam:DeleteUser", "iam:CreateAccessKey",
          "iam:UpdateAccessKey", "iam:CreateLoginProfile", "iam:UpdateLoginProfile",
          "iam:AttachUserPolicy", "iam:PutUserPolicy",
        ]
        Resource = "*"
      },
      {
        Effect   = "Deny"
        Action   = ["organizations:*", "account:*", "budgets:ModifyBudget", "budgets:DeleteBudget", "budgets:UpdateBudgetAction"]
        Resource = "*"
      },
      {
        Effect   = "Deny"
        Action   = "iam:*"
        Resource = local.github_roles
      },
      {
        Effect   = "Deny"
        Action   = ["s3:DeleteBucket", "s3:PutBucketPolicy"]
        Resource = aws_s3_bucket.state.arn
      }
    ]
  })

}
output "github_tf_plan_role_arn" {
  value = aws_iam_role.github_tf_plan.arn
}
output "github_tf_apply_role_arn" {
  value = aws_iam_role.github_tf_apply.arn
}
