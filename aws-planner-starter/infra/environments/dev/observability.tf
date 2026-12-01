resource "aws_cloudwatch_log_group" "planner" {

  for_each          = toset(["app", "proxy"])
  name              = "/${var.name}/${each.key}"
  retention_in_days = 14

}
resource "aws_sns_topic" "alerts" {
  name = "${var.name}-alerts"
}
resource "aws_sns_topic_subscription" "email" {

  count     = var.alert_email == null ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email

}
resource "aws_cloudwatch_metric_alarm" "ec2_status" {

  alarm_name          = "${var.name}-ec2-status"
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed"
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 2
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  dimensions = {
    InstanceId = aws_instance.web.id
  }
  treat_missing_data = "breaching"
  alarm_actions      = [aws_sns_topic.alerts.arn]

}
resource "aws_cloudwatch_metric_alarm" "cpu" {

  alarm_name          = "${var.name}-cpu"
  namespace           = "AWS/EC2"
  metric_name         = "CPUUtilization"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 3
  threshold           = 80
  comparison_operator = "GreaterThanThreshold"
  dimensions = {
    InstanceId = aws_instance.web.id
  }
  treat_missing_data = "missing"
  alarm_actions      = [aws_sns_topic.alerts.arn]

}
resource "aws_cloudwatch_metric_alarm" "memory" {

  alarm_name          = "${var.name}-memory"
  namespace           = "CWAgent"
  metric_name         = "mem_used_percent"
  statistic           = "Average"
  period              = 60
  evaluation_periods  = 5
  threshold           = 85
  comparison_operator = "GreaterThanThreshold"
  dimensions = {
    InstanceId = aws_instance.web.id
  }
  treat_missing_data = "missing"
  alarm_actions      = [aws_sns_topic.alerts.arn]

}
resource "aws_cloudwatch_metric_alarm" "disk" {
  for_each = toset(["/", "/var/lib/planner"])

  alarm_name          = "${var.name}-disk-${each.key == "/" ? "root" : "data"}"
  namespace           = "CWAgent"
  metric_name         = "disk_used_percent"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 2
  threshold           = 85
  comparison_operator = "GreaterThanThreshold"
  dimensions = {
    InstanceId = aws_instance.web.id
    path       = each.key
    fstype     = "xfs"
  }
  treat_missing_data = "missing"
  alarm_actions      = [aws_sns_topic.alerts.arn]

}
resource "aws_cloudwatch_metric_alarm" "rds_storage" {

  count               = var.enable_rds ? 1 : 0
  alarm_name          = "${var.name}-rds-free-storage"
  namespace           = "AWS/RDS"
  metric_name         = "FreeStorageSpace"
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 2
  threshold           = 5368709120
  comparison_operator = "LessThanThreshold"
  dimensions = {
    DBInstanceIdentifier = aws_db_instance.planner[0].identifier
  }
  treat_missing_data = "missing"
  alarm_actions      = [aws_sns_topic.alerts.arn]

}
resource "aws_cloudwatch_metric_alarm" "rds_cpu" {

  count               = var.enable_rds ? 1 : 0
  alarm_name          = "${var.name}-rds-cpu"
  namespace           = "AWS/RDS"
  metric_name         = "CPUUtilization"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 3
  threshold           = 80
  comparison_operator = "GreaterThanThreshold"
  dimensions = {
    DBInstanceIdentifier = aws_db_instance.planner[0].identifier
  }
  treat_missing_data = "missing"
  alarm_actions      = [aws_sns_topic.alerts.arn]

}
