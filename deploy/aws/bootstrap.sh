#!/usr/bin/env bash
# One-time set-up of the AWS server for Conversation Collection (D-132). Ubuntu 24.04, as root.
# Terraform's user data saves this script as /usr/local/sbin/ccp-bootstrap and runs it at first
# boot. That run stops after making the server's deploy key: add the key to GitHub (read-only),
# then run it again by hand:   sudo ccp-bootstrap
# The second run clones the repository to /opt/ccp, installs the deploy, backup, file-check,
# failure-email and restore-test timers and the metadata guard (ccp-imds-guard) and starts the CloudWatch agent. Safe to run
# again at any time (docs/DEPLOYMENT_AWS.md steps 5-6).
set -euo pipefail

APP_USER=ccp
APP_HOME=/home/ccp
APP_DIR=/opt/ccp
KEY="$APP_HOME/.ssh/deploy_key"
REPO_URL="${CCP_REPO_URL:-$(cat /etc/ccp/repo_url 2>/dev/null || true)}"
BRANCH="${CCP_BRANCH:-$(cat /etc/ccp/repo_branch 2>/dev/null || echo main)}"
CWAGENT=/opt/aws/amazon-cloudwatch-agent
say() { echo "bootstrap: $*"; }
fail() { say "FAILED: $*"; exit 1; }
as_app() { runuser -u "$APP_USER" -- env HOME="$APP_HOME" "$@"; }

# The CloudWatch agent: one version, installed only when the file is the one checked here and
# AWS's signature on it is good, made with AWS's agent key (its fingerprint as AWS's page prints
# it). Security audit 2026-12-08 (D-194); it was "latest", unchecked. To move it: the version,
# then the SHA-256 of a download whose signature you checked (docs/DEPLOYMENT_AWS.md 10.6).
CWAGENT_VERSION=1.300075.0b2061
CWAGENT_SHA256=7b22430a255ebdeae68398f83b1e36d10194c5dc8824526c0d4f26ce3b6ea696
CWAGENT_SIGNER=937616F3450B7D806CBD9725D58167303B789C72
install_cloudwatch_agent() {
  local dir base="https://amazoncloudwatch-agent.s3.amazonaws.com"
  dir="$(mktemp -d)"
  local deb="$base/ubuntu/amd64/$CWAGENT_VERSION/amazon-cloudwatch-agent.deb"
  curl -fsSL -o "$dir/agent.deb" "$deb"
  curl -fsSL -o "$dir/agent.deb.sig" "$deb.sig"
  curl -fsSL -o "$dir/agent.gpg" "$base/assets/amazon-cloudwatch-agent.gpg"
  echo "$CWAGENT_SHA256  $dir/agent.deb" | sha256sum -c --quiet \
    || fail "the CloudWatch agent's file is not the one expected ($CWAGENT_VERSION)"
  install -d -m 700 "$dir/gnupg"
  gpg --batch --quiet --homedir "$dir/gnupg" --import "$dir/agent.gpg"
  gpg --batch --homedir "$dir/gnupg" --with-colons --fingerprint | grep -qx "fpr:::::::::$CWAGENT_SIGNER:" \
    || fail "the CloudWatch agent's key is not AWS's ($CWAGENT_SIGNER)"
  gpg --batch --quiet --homedir "$dir/gnupg" --verify "$dir/agent.deb.sig" "$dir/agent.deb" \
    || fail "AWS's signature on the CloudWatch agent does not check out"
  dpkg -i "$dir/agent.deb"
  rm -rf "$dir"
}

[ "$(id -u)" = 0 ] || { say "run as root (sudo ccp-bootstrap)"; exit 1; }
[ -n "$REPO_URL" ] || { say "set CCP_REPO_URL=git@github.com:<owner>/<repo>.git"; exit 1; }
install -d -m 755 /etc/ccp
echo "$REPO_URL" > /etc/ccp/repo_url
echo "$BRANCH" > /etc/ccp/repo_branch

# 1. Docker with Compose and Buildx, git, the CloudWatch agent. Ubuntu installs security updates by
#    itself (unattended-upgrades); it does not reboot by itself (docs/DEPLOYMENT_AWS.md 10.6).
say "installing packages"
export DEBIAN_FRONTEND=noninteractive
APT=(apt-get -o DPkg::Lock::Timeout=600)  # at first boot Ubuntu's own updates may hold the lock
"${APT[@]}" update -q
"${APT[@]}" install -yq docker.io docker-compose-v2 docker-buildx git curl gpg openssl python3 unattended-upgrades
if [ ! -f /etc/docker/daemon.json ]; then
  # live-restore: containers keep running while Docker itself is updated.
  echo '{"live-restore": true, "log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "3"}}' \
    > /etc/docker/daemon.json
  systemctl restart docker
fi
systemctl enable --now docker
if ! dpkg -s amazon-cloudwatch-agent >/dev/null 2>&1; then
  install_cloudwatch_agent
fi

# 2. 2 GB swap (the web build needs memory while the site keeps running); Redis's advice.
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
echo 'vm.overcommit_memory = 1' > /etc/sysctl.d/90-ccp.conf
sysctl -q -p /etc/sysctl.d/90-ccp.conf

# 3. The app user: owns the checkout and .env, runs deploys and backups, may use Docker (which is
#    as good as root: so .env, readable by ccp only, is in effect a root-only file).
id "$APP_USER" >/dev/null 2>&1 \
  || useradd --system --create-home --home-dir "$APP_HOME" --shell /bin/bash "$APP_USER"
usermod -aG docker,systemd-journal "$APP_USER"  # Docker; read the journal
install -d -o "$APP_USER" -g "$APP_USER" -m 700 "$APP_HOME/.ssh"
install -d -o "$APP_USER" -g "$APP_USER" -m 755 /var/log/ccp
touch /var/log/ccp/operations.log && chown "$APP_USER:$APP_USER" /var/log/ccp/operations.log

# 4. Read-only deploy key for GitHub, and GitHub's published host key (docs.github.com, "GitHub's
#    SSH key fingerprints": SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU), so nothing else
#    can pose as GitHub.
[ -f "$KEY" ] || as_app ssh-keygen -q -t ed25519 -N '' -C ccp-server-deploy-key -f "$KEY"
printf 'Host github.com\n  IdentityFile %s\n  IdentitiesOnly yes\n  StrictHostKeyChecking yes\n' "$KEY" \
  > "$APP_HOME/.ssh/config"
echo 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' \
  > "$APP_HOME/.ssh/known_hosts"
chown "$APP_USER:$APP_USER" "$APP_HOME/.ssh/config" "$APP_HOME/.ssh/known_hosts"
chmod 600 "$APP_HOME/.ssh/config"

# 5. The code. Stops here until GitHub accepts the deploy key.
if [ ! -d "$APP_DIR/.git" ]; then
  if ! as_app git ls-remote "$REPO_URL" >/dev/null 2>&1; then
    say "GitHub does not accept this server's key yet. Add it as a deploy key:"
    say "GitHub > the repository > Settings > Deploy keys > Add deploy key; 'Allow write access' OFF."
    cat "$KEY.pub"
    say "Then run: sudo ccp-bootstrap"
    exit 0
  fi
  install -d -o "$APP_USER" -g "$APP_USER" -m 750 "$APP_DIR"
  as_app git clone --quiet --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
install -d -o "$APP_USER" -g "$APP_USER" -m 700 "$APP_DIR/deploy/aws/certs" "$APP_DIR/deploy/aws/.state"

# 6. Timers (deploy on push, daily backup, weekly check of the stored files, failure emails every
#    5 minutes, monthly restore test; D-204), the guard that keeps
#    web and caddy off the instance metadata address (the server's S3 role), log rotation,
#    CloudWatch agent (disk and memory figures, the deploy, backup and file-check log).
install -m 644 "$APP_DIR"/deploy/aws/systemd/ccp-*.service "$APP_DIR"/deploy/aws/systemd/ccp-*.timer \
  /etc/systemd/system/
printf '/var/log/ccp/*.log {\n  monthly\n  rotate 12\n  compress\n  missingok\n  notifempty\n  copytruncate\n}\n' \
  > /etc/logrotate.d/ccp
install -m 644 "$APP_DIR/deploy/aws/cloudwatch-agent.json" "$CWAGENT/etc/ccp.json"
"$CWAGENT/bin/amazon-cloudwatch-agent-ctl" -a fetch-config -m ec2 -s -c "file:$CWAGENT/etc/ccp.json"
systemctl daemon-reload
systemctl enable --now ccp-deploy.timer ccp-backup.timer ccp-verify.timer ccp-alerts.timer \
  ccp-restore-check.timer ccp-imds-guard.service

say "done. Next: $APP_DIR/deploy/aws/.env and the first deploy (docs/DEPLOYMENT_AWS.md steps 6-7)."
