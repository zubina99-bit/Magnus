variable "github_repository" {
  type        = string
  default     = "zubina99-bit@322614379/Magnus@1478187602"
  description = "GitHub OIDC subject prefix (immutable owner@id/repo@id form) allowed to assume the deploy role."
}

resource "aws_iam_openid_connect_provider" "github" {

  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]

}
resource "aws_iam_role" "github_deploy" {

  name                 = "${var.name}-github-deploy"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17", Statement = [{
      Effect = "Allow", Principal = {
        Federated = aws_iam_openid_connect_provider.github.arn
      }, Action   = "sts:AssumeRoleWithWebIdentity",
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub" = "repo:${var.github_repository}:environment:dev"
        }
      }
    }]
  })

}
resource "aws_iam_role_policy" "github_deploy" {

  role = aws_iam_role.github_deploy.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      {
        Effect   = "Allow",
        Action   = ["s3:PutObject", "s3:GetObject"],
        Resource = "${aws_s3_bucket.storage["releases"].arn}/releases/*"
      },
      {
        Effect   = "Allow",
        Action   = ["s3:ListBucket"],
        Resource = aws_s3_bucket.storage["releases"].arn,
        Condition = {
          StringLike = {
            "s3:prefix" = ["releases/*"]
          }
        }
      },
      {
        Effect = "Allow",
        Action = ["ssm:SendCommand"],
        Resource = [
          "arn:aws:ec2:${var.region}:${data.aws_caller_identity.current.account_id}:instance/${aws_instance.web.id}",
          aws_ssm_document.deploy.arn
        ]
      },
      {
        Effect   = "Allow",
        Action   = ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"],
        Resource = "*"
      }
    ]
  })

}
resource "aws_ssm_document" "deploy" {

  name            = "${var.name}-deploy"
  document_type   = "Command"
  document_format = "JSON"
  content = jsonencode({
    schemaVersion = "2.2",
    description   = "Deploy an immutable planner release to ${var.name}.",
    parameters = {
      releaseId = {
        type           = "String",
        description    = "Release id: <yyyyMMddHHmmss>-<first 12 sha256 hex>",
        allowedPattern = "^[0-9]{14}-[0-9a-f]{12}$"
      }
    },
    mainSteps = [{
      action = "aws:runShellScript",
      name   = "deploy",
      inputs = {
        runCommand = [
          "set -euo pipefail",
          "export AWS_DEFAULT_REGION=${var.region}",
          "/usr/local/sbin/planner-deploy '{{ releaseId }}' '${aws_s3_bucket.storage["releases"].id}'"
        ]
      }
    }]
  })

}
output "github_deploy_role_arn" {
  value = aws_iam_role.github_deploy.arn
}
output "deploy_document_name" {
  value = aws_ssm_document.deploy.name
}
