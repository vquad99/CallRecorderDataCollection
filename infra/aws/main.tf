# The server: one EC2 instance in the account's default VPC, an Elastic IP, its role, and the
# shell access for admins (Session Manager; no SSH port).

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

# The default VPC: public subnets in every zone, nothing to pay for (no NAT). An account without
# one: `aws ec2 create-default-vpc --region ap-south-1`.
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}

data "aws_subnet" "server" {
  vpc_id            = data.aws_vpc.default.id
  availability_zone = var.availability_zone
  default_for_az    = true
}

# Canonical's current Ubuntu 24.04 LTS image. ignore_changes below: a newer image never replaces
# the running server.
data "aws_ssm_parameter" "ubuntu" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

locals {
  arn_prefix = "arn:${data.aws_partition.current.partition}"
}

# --- network rules

resource "aws_security_group" "server" {
  name        = "${var.name}-server"
  description = "Conversation Collection server: web from Cloudflare only, no SSH"
  vpc_id      = data.aws_vpc.default.id
}

resource "aws_vpc_security_group_ingress_rule" "web" {
  for_each = { for pair in setproduct(var.web_ingress_cidrs, [80, 443]) : "${pair[0]}:${pair[1]}" => pair }

  security_group_id = aws_security_group.server.id
  description       = "web"
  cidr_ipv4         = each.value[0]
  from_port         = each.value[1]
  to_port           = each.value[1]
  ip_protocol       = "tcp"
}

# Out: only the ports the server uses (D-194; it was every port): egress_tcp_ports (22 git over SSH
# to GitHub, 80 Ubuntu's package mirrors, 443 HTTPS: GitHub, Docker Hub, S3, CloudWatch, Systems
# Manager, TxContact, Let's Encrypt; 587 SMTP), NTP, and RDS. Security groups never filter
# Amazon's DNS, the instance metadata or the Amazon Time Sync Service.
resource "aws_vpc_security_group_egress_rule" "server" {
  for_each = toset([for port in var.egress_tcp_ports : tostring(port)])

  security_group_id = aws_security_group.server.id
  description       = "out tcp ${each.value}"
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = tonumber(each.value)
  to_port           = tonumber(each.value)
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "server_ntp" {
  security_group_id = aws_security_group.server.id
  description       = "out ntp"
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 123
  to_port           = 123
  ip_protocol       = "udp"
}

resource "aws_vpc_security_group_egress_rule" "server_to_db" {
  security_group_id            = aws_security_group.server.id
  description                  = "RDS"
  referenced_security_group_id = aws_security_group.db.id
  from_port                    = 5432
  to_port                      = 5432
  ip_protocol                  = "tcp"
}

# --- the server's role: Session Manager, CloudWatch agent and container logs, the recordings bucket
#
# Only what each of these uses (D-190), no AWS managed policy: AmazonSSMManagedInstanceCore can read
# every Parameter Store value in the account (ssm:GetParameter on *), CloudWatchAgentServerPolicy
# can write any metric namespace and any log group. api and the workers reach this role too (hop
# limit 2 below), so these rights are theirs as well: still the server's own figures and logs, never
# the rest of the client's account.

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "server" {
  name               = "${var.name}-server"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

# A shell through Session Manager, nothing else of Systems Manager (no Run Command, no parameters):
# AWS's own Session-Manager-only instance policy.
data "aws_iam_policy_document" "session_manager" {
  statement {
    sid = "SessionManagerOnly"
    actions = [
      "ssm:UpdateInstanceInformation",
      "ssmmessages:CreateControlChannel",
      "ssmmessages:CreateDataChannel",
      "ssmmessages:OpenControlChannel",
      "ssmmessages:OpenDataChannel",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "session_manager" {
  name   = "session-manager"
  role   = aws_iam_role.server.id
  policy = data.aws_iam_policy_document.session_manager.json
}

# The CloudWatch agent (disk and memory figures, the operations log; deploy/aws/cloudwatch-agent.json)
# and Docker's log driver (deploy/aws/docker-compose.awslogs.yml): figures only under the agent's
# namespace, log lines only into this set-up's two log groups (made in monitoring.tf, so no
# CreateLogGroup). The two EC2 reads are the managed policy's; they change nothing.
data "aws_iam_policy_document" "logs_and_figures" {
  statement {
    sid       = "FiguresUnderCCPOnly"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "cloudwatch:namespace"
      values   = ["CCP"]
    }
  }
  statement {
    sid       = "TheServersOwnLogGroups"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = flatten([for group in [aws_cloudwatch_log_group.app, aws_cloudwatch_log_group.operations] : [group.arn, "${group.arn}:*"]])
  }
  # Session Manager's records of each shell (audit.tf, D-194): the SSM Agent adds them to their
  # own log group, and looks the group up first.
  statement {
    sid       = "SessionRecords"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = [aws_cloudwatch_log_group.sessions.arn, "${aws_cloudwatch_log_group.sessions.arn}:*"]
  }
  statement {
    sid       = "SessionManagerFindsItsLogGroup"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["*"]
  }
  statement {
    sid       = "AgentLooksUpItsServer"
    actions   = ["ec2:DescribeTags", "ec2:DescribeVolumes"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "logs_and_figures" {
  name   = "logs-and-figures"
  role   = aws_iam_role.server.id
  policy = data.aws_iam_policy_document.logs_and_figures.json
}

resource "aws_iam_role_policy" "recordings" {
  name   = "recordings-bucket"
  role   = aws_iam_role.server.id
  policy = data.aws_iam_policy_document.recordings_access.json
}

resource "aws_iam_instance_profile" "server" {
  name = "${var.name}-server"
  role = aws_iam_role.server.name
}

# --- the server

resource "aws_instance" "server" {
  ami                     = data.aws_ssm_parameter.ubuntu.insecure_value
  instance_type           = var.instance_type
  subnet_id               = data.aws_subnet.server.id
  vpc_security_group_ids  = [aws_security_group.server.id]
  iam_instance_profile    = aws_iam_instance_profile.server.name
  disable_api_termination = true

  # First boot: saves and runs deploy/aws/bootstrap.sh (Docker, git, CloudWatch agent, the ccp
  # user and its deploy key).
  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    repo_url      = var.repo_url
    repo_branch   = var.repo_branch
    bootstrap_b64 = filebase64("${path.module}/../../deploy/aws/bootstrap.sh")
  })

  # IMDSv2 only. Hop limit 2: api and the workers, in containers one network hop further, use the
  # role too. web and caddy, which face the internet, are kept off the metadata address by
  # deploy/aws/systemd/ccp-imds-guard.service (bootstrap.sh turns it on).
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gb
    encrypted             = true
    delete_on_termination = true
  }

  # Image builds and audio processing burst above the t3 baseline; "unlimited" never slows them
  # down, at a small extra charge when the average stays high.
  credit_specification {
    cpu_credits = "unlimited"
  }

  tags = {
    Name = "${var.name}-server"
  }

  lifecycle {
    ignore_changes = [ami, user_data]
  }
}

resource "aws_eip" "server" {
  domain   = "vpc"
  instance = aws_instance.server.id

  tags = {
    Name = "${var.name}-server"
  }
}

# --- admins: a shell on this server through Session Manager, nothing else

data "aws_iam_policy_document" "admin_session" {
  statement {
    sid     = "ShellOnThisServer"
    actions = ["ssm:StartSession"]
    resources = [
      aws_instance.server.arn,
      "${local.arn_prefix}:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:document/SSM-SessionManagerRunShell",
    ]
    condition {
      test     = "BoolIfExists"
      variable = "ssm:SessionDocumentAccessCheck"
      values   = ["true"]
    }
  }

  statement {
    sid       = "OwnSessions"
    actions   = ["ssm:TerminateSession", "ssm:ResumeSession"]
    resources = ["${local.arn_prefix}:ssm:*:*:session/$${aws:userid}-*", "${local.arn_prefix}:ssm:*:*:session/$${aws:username}-*"]
  }

  statement {
    sid = "SeeTheServerInTheConsole"
    actions = [
      "ssm:DescribeSessions",
      "ssm:GetConnectionStatus",
      "ssm:DescribeInstanceInformation",
      "ssm:DescribeInstanceProperties",
      "ec2:DescribeInstances",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "admin_session" {
  name        = "${var.name}-admin-session"
  description = "Open a shell on the Conversation Collection server with Session Manager"
  policy      = data.aws_iam_policy_document.admin_session.json
}

resource "aws_iam_group" "admins" {
  name = "${var.name}-admins"
}

resource "aws_iam_group_policy_attachment" "admins" {
  group      = aws_iam_group.admins.name
  policy_arn = aws_iam_policy.admin_session.arn
}

# The IAM users in the admins group open a shell only after signing in with MFA (D-194). A policy
# of its own, on that group only: roles and IAM Identity Center sessions (given
# admin_session_policy_arn) carry no MFA flag and would be shut out. AWS recommends BoolIfExists
# here; with an access key, first get an MFA session:
#   aws sts get-session-token --serial-number <the user's MFA device ARN> --token-code <code>
data "aws_iam_policy_document" "admin_mfa" {
  statement {
    sid       = "NoShellWithoutMFA"
    effect    = "Deny"
    actions   = ["ssm:StartSession", "ssm:ResumeSession"]
    resources = ["*"]
    condition {
      test     = "BoolIfExists"
      variable = "aws:MultiFactorAuthPresent"
      values   = ["false"]
    }
  }
}

resource "aws_iam_policy" "admin_mfa" {
  name        = "${var.name}-admin-mfa"
  description = "No Session Manager shell on the Conversation Collection server without MFA"
  policy      = data.aws_iam_policy_document.admin_mfa.json
}

resource "aws_iam_group_policy_attachment" "admins_mfa" {
  group      = aws_iam_group.admins.name
  policy_arn = aws_iam_policy.admin_mfa.arn
}

resource "aws_iam_user_group_membership" "admins" {
  for_each = toset(var.admin_iam_users)

  user   = each.value
  groups = [aws_iam_group.admins.name]
}
