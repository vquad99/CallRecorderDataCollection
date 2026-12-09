# Logs and alarms. The app also emails its own alerts (ALERT_EMAIL, D-109: storage or Redis down,
# recordings stuck or failed, calls waiting for a person); these alarms cover the machine around it.
# What to do for each alarm: docs/DEPLOYMENT_AWS.md 10.4.
#
# The log group names are fixed: the server's files use them (deploy/aws/env.example
# AWS_LOG_GROUP, deploy/aws/cloudwatch-agent.json). The CloudWatch agent publishes the disk and
# memory figures under the namespace "CCP", the only one the server's role may write (main.tf, D-190).

resource "aws_cloudwatch_log_group" "app" {
  name              = "/ccp/app"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "operations" {
  name              = "/ccp/operations"
  retention_in_days = var.log_retention_days
}

resource "aws_sns_topic" "alarms" {
  name = "${var.name}-alarms"
}

resource "aws_sns_topic_subscription" "alarm_email" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

locals {
  alarm_actions = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "server_status" {
  alarm_name          = "${var.name}-server-status-check"
  alarm_description   = "The server failed an EC2 status check (hardware, network or the system itself)."
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed"
  dimensions          = { InstanceId = aws_instance.server.id }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

resource "aws_cloudwatch_metric_alarm" "server_cpu" {
  alarm_name          = "${var.name}-server-cpu-high"
  alarm_description   = "Server CPU above 85% for 15 minutes (a deploy's build takes a few minutes; this is longer)."
  namespace           = "AWS/EC2"
  metric_name         = "CPUUtilization"
  dimensions          = { InstanceId = aws_instance.server.id }
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 3
  threshold           = 85
  comparison_operator = "GreaterThanThreshold"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

# No figures for 5 minutes counts as an alarm: the CloudWatch agent has stopped, and with it the
# memory figures and the operations log (so the FAILED and backup alarms below go quiet too). Also
# in ALARM from terraform apply until the second ccp-bootstrap starts the agent.
resource "aws_cloudwatch_metric_alarm" "server_disk" {
  alarm_name          = "${var.name}-server-disk-80"
  alarm_description   = "Server disk more than 80% full (Docker images, build cache, work files), or no disk figures for 5 minutes (the CloudWatch agent stopped)."
  namespace           = "CCP"
  metric_name         = "disk_used_percent"
  dimensions          = { InstanceId = aws_instance.server.id }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 80
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

# Ten minutes, longer than an image build's peak. A stopped agent is reported by the disk alarm.
resource "aws_cloudwatch_metric_alarm" "server_memory" {
  alarm_name          = "${var.name}-server-memory-90"
  alarm_description   = "Server memory more than 90% used for 10 minutes (Redis's queue, the workers, an image build)."
  namespace           = "CCP"
  metric_name         = "mem_used_percent"
  dimensions          = { InstanceId = aws_instance.server.id }
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 2
  threshold           = 90
  comparison_operator = "GreaterThanThreshold"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

resource "aws_cloudwatch_metric_alarm" "db_storage" {
  alarm_name          = "${var.name}-db-free-storage-low"
  alarm_description   = "Database disk has less than 2 GB free (it grows by itself up to db_max_storage_gb)."
  namespace           = "AWS/RDS"
  metric_name         = "FreeStorageSpace"
  dimensions          = { DBInstanceIdentifier = aws_db_instance.db.identifier }
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 2147483648
  comparison_operator = "LessThanThreshold"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

# RDS's own events about the database (restarted or stopped, failed, storage running out,
# maintenance) by email through the same topic. The topic's default policy lets RDS in this account
# publish to it.
resource "aws_db_event_subscription" "db" {
  name             = "${var.name}-db-events"
  sns_topic        = aws_sns_topic.alarms.arn
  source_type      = "db-instance"
  source_ids       = [aws_db_instance.db.identifier]
  event_categories = ["availability", "failover", "failure", "low storage", "maintenance"]
}

# deploy/aws/deploy.sh, backup.sh and verify_assets.sh write "deploy: FAILED ...", "backup: FAILED
# ..." and "verify-assets: FAILED ..." to /var/log/ccp/operations.log, which the CloudWatch agent
# sends to /ccp/operations.
resource "aws_cloudwatch_log_metric_filter" "ops_failed" {
  name           = "${var.name}-deploy-or-backup-failed"
  log_group_name = aws_cloudwatch_log_group.operations.name
  pattern        = "FAILED"

  metric_transformation {
    name      = "OpsFailed"
    namespace = "CCP"
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "ops_failed" {
  alarm_name          = "${var.name}-deploy-or-backup-failed"
  alarm_description   = "A deploy, the daily backup or the weekly check of the stored files failed. Read /var/log/ccp/operations.log or the /ccp/operations log group."
  namespace           = "CCP"
  metric_name         = "OpsFailed"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
}

# backup.sh writes "backup: ccp-<time>.dump stored" after each daily dump (ccp-backup.timer, 20:30
# UTC). A restore's "restored ..." line does not match.
resource "aws_cloudwatch_log_metric_filter" "backup_stored" {
  name           = "${var.name}-backup-stored"
  log_group_name = aws_cloudwatch_log_group.operations.name
  pattern        = "\"backup:\" \".dump stored\""

  metric_transformation {
    name      = "BackupStored"
    namespace = "CCP"
    value     = "1"
  }
}

# No stored dump for 26 hours (a day, plus time for a slow dump). Missing data counts: a timer that
# never ran, a run stopped by its 2-hour limit, or a stopped CloudWatch agent writes no line. Hourly
# periods (26 of them is within CloudWatch's 7-day limit for periods of an hour or more). Also in
# ALARM from terraform apply until the first nightly dump after the first deploy.
resource "aws_cloudwatch_metric_alarm" "backup_missing" {
  alarm_name          = "${var.name}-backup-missing"
  alarm_description   = "No database dump stored in the last 26 hours. Read /var/log/ccp/operations.log and journalctl -u ccp-backup."
  namespace           = "CCP"
  metric_name         = "BackupStored"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 26
  datapoints_to_alarm = 26
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}
