#!/usr/bin/env bash
# Deploy CCO to one EC2 instance with Terraform (runbook section 6, design 13.1), then
# wait until /healthz answers. Only your current public IP can reach the dashboard, unless
# PUBLIC_ACCESS=1 opens it to everyone (for evaluators).
#
# Usage: scripts/deploy/deploy.sh               asks before applying
#        AUTO_APPROVE=1 scripts/deploy/deploy.sh   applies without asking
#        PUBLIC_ACCESS=1 scripts/deploy/deploy.sh  opens port 80 to the internet
#        LIVE_DEMO_THRESHOLDS=1 scripts/deploy/deploy.sh  loosened thresholds for the live demo
# Optional: AWS_PROFILE (default cco), AWS_REGION (default eu-north-1), OPERATOR_CIDR,
#           GIT_REPO_URL (default: this clone's origin), GIT_REF (default main).
set -euo pipefail

cd "$(dirname "$0")/../.."
export AWS_PROFILE="${AWS_PROFILE:-cco}"
REGION="${AWS_REGION:-eu-north-1}"
TF_DIR="infra/terraform"
GIT_REF="${GIT_REF:-main}"
# The instance clones over HTTPS, so turn an SSH remote into its HTTPS form.
GIT_REPO_URL="${GIT_REPO_URL:-$(git remote get-url origin | sed -E 's#^git@github\.com:#https://github.com/#')}"
OPERATOR_CIDR="${OPERATOR_CIDR:-$(curl -fsS --max-time 10 https://checkip.amazonaws.com | tr -d '[:space:]')/32}"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-900}"
PUBLIC_ACCESS="${PUBLIC_ACCESS:-0}"
live_demo=false
[[ "${LIVE_DEMO_THRESHOLDS:-0}" == "1" ]] && live_demo=true
public=false
audience="${OPERATOR_CIDR} only"
if [[ "$PUBLIC_ACCESS" == "1" ]]; then
  public=true
  audience="everyone (public_access)"
fi

echo "deploy: ${GIT_REPO_URL} at ${GIT_REF} to ${REGION}, open to ${audience}"
terraform -chdir="$TF_DIR" init -input=false
approve=()
[[ "${AUTO_APPROVE:-0}" == "1" ]] && approve=(-auto-approve)
terraform -chdir="$TF_DIR" apply -input=false ${approve[@]+"${approve[@]}"} \
  -var "aws_region=${REGION}" -var "operator_cidr=${OPERATOR_CIDR}" \
  -var "git_repo_url=${GIT_REPO_URL}" -var "git_ref=${GIT_REF}" -var "public_access=${public}" \
  -var "live_demo_thresholds=${live_demo}"

url=$(terraform -chdir="$TF_DIR" output -raw app_url)
echo "deploy: waiting up to ${HEALTH_TIMEOUT_SECONDS}s for ${url}/healthz (the first boot builds the image)"
deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))
until curl -fsS --max-time 5 "${url}/healthz" >/dev/null 2>&1; do
  if ((SECONDS >= deadline)); then
    echo "deploy: /healthz did not answer. Check /var/log/cco-bootstrap.log through SSM Session Manager." >&2
    exit 1
  fi
  sleep 10
done
echo "deploy: healthy. Dashboard: ${url}"
