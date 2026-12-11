#!/usr/bin/env bash
# Create the live demo's three waste resources (design 14), each tagged project=cco and
# cco:demo=true, so scripts/teardown.sh can find and delete them:
#   1. a 1 GB gp3 volume that is never attached        -> AWS-EBS-UNATTACHED
#   2. an Elastic IP that is never associated          -> AWS-EIP-IDLE
#   3. a snapshot of a temporary 1 GB volume, which is
#      then deleted, so the snapshot has no source     -> AWS-SNAPSHOT-ORPHANED
# Together they cost under 0.01 USD per hour.
#
# Usage: scripts/demo/seed_waste.sh     uses AWS_PROFILE (default cco) and eu-north-1
set -euo pipefail

export AWS_PROFILE="${AWS_PROFILE:-cco}"
REGION="${AWS_REGION:-eu-north-1}"
AZ="${DEMO_AZ:-${REGION}a}"

ec2() { aws ec2 --region "$REGION" --output text "$@"; }
tags() { echo "ResourceType=$1,Tags=[{Key=project,Value=cco},{Key=cco:demo,Value=true},{Key=Name,Value=$2}]"; }

existing=$(ec2 describe-volumes --filters "Name=tag:cco:demo,Values=true" --query 'length(Volumes)')
if ((existing > 0)); then
  echo "seed_waste: demo resources already exist. Run scripts/teardown.sh with SKIP_TERRAFORM=1 first." >&2
  exit 1
fi

volume=$(ec2 create-volume --availability-zone "$AZ" --size 1 --volume-type gp3 \
  --tag-specifications "$(tags volume cco-demo-unattached-volume)" --query VolumeId)
echo "seed_waste: unattached volume ${volume}"

read -r allocation public_ip < <(ec2 allocate-address --domain vpc \
  --tag-specifications "$(tags elastic-ip cco-demo-idle-eip)" --query '[AllocationId,PublicIp]')
echo "seed_waste: idle Elastic IP ${public_ip} (${allocation})"

# The temporary volume carries the demo tag too, so teardown finds it if this script stops early.
temporary=$(ec2 create-volume --availability-zone "$AZ" --size 1 --volume-type gp3 \
  --tag-specifications "$(tags volume cco-demo-temporary-volume)" --query VolumeId)
ec2 wait volume-available --volume-ids "$temporary"
snapshot=$(ec2 create-snapshot --volume-id "$temporary" --description "CCO demo: orphaned snapshot" \
  --tag-specifications "$(tags snapshot cco-demo-orphaned-snapshot)" --query SnapshotId)
ec2 wait snapshot-completed --snapshot-ids "$snapshot"
ec2 delete-volume --volume-id "$temporary"
echo "seed_waste: orphaned snapshot ${snapshot} (its source volume ${temporary} is deleted)"

ec2 wait volume-available --volume-ids "$volume"
echo "seed_waste: done. Start an AWS scan of ${REGION} from the dashboard."
