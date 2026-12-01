data "aws_ssm_parameter" "al2023" {

  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"

}
resource "aws_iam_role" "ec2" {

  name = "${var.name}-ec2"
  assume_role_policy = jsonencode({
    Version = "2012-10-17", Statement = [{

      Effect = "Allow", Principal = {
        Service = "ec2.amazonaws.com"
      }, Action = "sts:AssumeRole"

    }]
  })

}
resource "aws_iam_role_policy_attachment" "ssm" {

  role       = aws_iam_role.ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"

}
resource "aws_iam_role_policy" "runtime" {

  role = aws_iam_role.ec2.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      {
        Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.storage["releases"].arn}/releases/*"
      },
      {
        Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.storage["backups"].arn}/backups/*"
      },
      {
        Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"], Resource = [for group in aws_cloudwatch_log_group.planner : "${group.arn}:*"]
      },
      {
        Effect = "Allow", Action = ["cloudwatch:PutMetricData"], Resource = "*", Condition = {
          StringEquals = {
            "cloudwatch:namespace" = "CWAgent"
          }
        }
      }
    ]
  })

}
resource "aws_iam_role_policy" "rds_connect" {

  # IAM database authentication: the app connects as planner_app with a token.
  count = var.enable_rds ? 1 : 0
  role  = aws_iam_role.ec2.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      {
        Effect   = "Allow"
        Action   = ["rds-db:connect"]
        Resource = "arn:aws:rds-db:${var.region}:${data.aws_caller_identity.current.account_id}:dbuser:${aws_db_instance.planner[0].resource_id}/planner_app"
      }
    ]
  })

}
resource "aws_iam_role_policy" "db_admin" {

  # Temporary escape hatch for cutover only (set host_db_admin_access = true,
  # run the cutover, then turn it off again).
  count = var.enable_rds && var.host_db_admin_access ? 1 : 0
  role  = aws_iam_role.ec2.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_db_instance.planner[0].master_user_secret[0].secret_arn
      }
    ]
  })

}
resource "aws_iam_instance_profile" "web" {
  name = "${var.name}-web"
  role = aws_iam_role.ec2.name
}
resource "aws_instance" "web" {

  ami                    = data.aws_ssm_parameter.al2023.value
  instance_type          = "t3.small"
  subnet_id              = aws_subnet.web.id
  vpc_security_group_ids = [aws_security_group.web.id]
  iam_instance_profile   = aws_iam_instance_profile.web.name
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }
  root_block_device {
    volume_size = 16
    volume_type = "gp3"
    encrypted   = true
  }
  tags = {
    Name = var.name
  }
  # Intentionally no application installer: foundation is not a running website.

}
resource "aws_eip" "web" {
  instance = aws_instance.web.id
  domain   = "vpc"
}
resource "aws_ebs_volume" "data" {

  availability_zone = aws_subnet.web.availability_zone
  size              = 20
  type              = "gp3"
  encrypted         = true
  tags = {
    Name = "${var.name}-sqlite-data"
  }
  lifecycle {
    prevent_destroy = true
  }

}
resource "aws_volume_attachment" "data" {

  device_name = "/dev/sdf"
  volume_id   = aws_ebs_volume.data.id
  instance_id = aws_instance.web.id
  # On Nitro Linux, identify the device by volume ID, not this API device name.

}
