# Who did what (D-194; security audit 2026-12-08, L8): every shell opened on the server with
# Session Manager, and every call to the account's AWS APIs (CloudTrail).

# --- Session Manager: what was typed and shown in each shell, uploaded when the session ends.
#
# Session Manager's settings are one document per account and Region, SSM-SessionManagerRunShell.
# If the account already has it (someone saved Session Manager's preferences in the console),
# `terraform apply` stops with "DocumentAlreadyExists": import it first
#   terraform import 'aws_ssm_document.session_preferences[0]' SSM-SessionManagerRunShell
# or set session_manager_preferences = false and make the same settings in the console.
# The log group uses CloudWatch's own encryption, not a KMS key: so "encrypted log groups only" is
# off (AWS: clear it "if encryption isn't allowed on the log group").

resource "aws_cloudwatch_log_group" "sessions" {
  name              = "/ccp/sessions"
  retention_in_days = var.session_log_retention_days
}

resource "aws_ssm_document" "session_preferences" {
  count = var.session_manager_preferences ? 1 : 0

  name            = "SSM-SessionManagerRunShell"
  document_type   = "Session"
  document_format = "JSON"
  content = jsonencode({
    schemaVersion = "1.0"
    description   = "Session Manager settings: every shell recorded in CloudWatch Logs (Conversation Collection)"
    sessionType   = "Standard_Stream"
    inputs = {
      s3BucketName                = ""
      s3KeyPrefix                 = ""
      s3EncryptionEnabled         = false
      cloudWatchLogGroupName      = aws_cloudwatch_log_group.sessions.name
      cloudWatchEncryptionEnabled = false
      cloudWatchStreamingEnabled  = false
      kmsKeyId                    = ""
      runAsEnabled                = false
      runAsDefaultUser            = ""
      idleSessionTimeout          = "20"
      maxSessionDuration          = ""
      shellProfile                = { windows = "", linux = "" }
    }
  })
}

# --- CloudTrail: every Region, the account's own management events (who changed a role, a bucket,
# a security group, who opened a session), kept trail_retention_days in a bucket of its own, with
# CloudTrail's file checks (digest files). Off with cloudtrail = false when the account already
# has a trail (an organization trail, for example): one copy of management events is free, a
# second is charged.

locals {
  trail_name = "${var.name}-trail"
  trail_arn  = "${local.arn_prefix}:cloudtrail:${var.region}:${data.aws_caller_identity.current.account_id}:trail/${local.trail_name}"
}

resource "aws_s3_bucket" "trail" {
  count  = var.cloudtrail ? 1 : 0
  bucket = "${var.name}-trail-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_public_access_block" "trail" {
  count  = var.cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "trail" {
  count  = var.cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "trail" {
  count  = var.cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "trail" {
  count  = var.cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id

  rule {
    id     = "keep-trail-retention-days"
    status = "Enabled"
    filter {}
    expiration {
      days = var.trail_retention_days
    }
  }
}

# CloudTrail's own two statements (AWS: "Amazon S3 bucket policy for CloudTrail"), for this trail only.
data "aws_iam_policy_document" "trail_bucket" {
  count = var.cloudtrail ? 1 : 0

  statement {
    sid       = "AWSCloudTrailAclCheck20150319"
    actions   = ["s3:GetBucketAcl"]
    resources = [aws_s3_bucket.trail[0].arn]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }

  statement {
    sid       = "AWSCloudTrailWrite20150319"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.trail[0].arn}/AWSLogs/${data.aws_caller_identity.current.account_id}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }
}

resource "aws_s3_bucket_policy" "trail" {
  count  = var.cloudtrail ? 1 : 0
  bucket = aws_s3_bucket.trail[0].id
  policy = data.aws_iam_policy_document.trail_bucket[0].json

  depends_on = [aws_s3_bucket_public_access_block.trail]
}

resource "aws_cloudtrail" "account" {
  count = var.cloudtrail ? 1 : 0

  name                          = local.trail_name
  s3_bucket_name                = aws_s3_bucket.trail[0].id
  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true

  depends_on = [aws_s3_bucket_policy.trail]
}
