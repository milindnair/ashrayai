#!/usr/bin/env bash
set -euo pipefail

AWS_REGION="${AWS_REGION:-ap-south-1}"
S3_BUCKET="${S3_BUCKET:?Set S3_BUCKET to a globally unique bucket name}"
SHELTERS_TABLE="${DYNAMODB_SHELTERS_TABLE:-AshrayShelters}"
INCIDENTS_TABLE="${DYNAMODB_INCIDENTS_TABLE:-AshrayIncidents}"
RESERVATIONS_TABLE="${DYNAMODB_RESERVATIONS_TABLE:-AshrayReservations}"

create_table() {
  local table="$1" key="$2"
  if aws dynamodb describe-table --table-name "$table" --region "$AWS_REGION" >/dev/null 2>&1; then
    echo "DynamoDB table already exists: $table"
  else
    aws dynamodb create-table --table-name "$table" \
      --attribute-definitions "AttributeName=$key,AttributeType=S" \
      --key-schema "AttributeName=$key,KeyType=HASH" \
      --billing-mode PAY_PER_REQUEST --region "$AWS_REGION" >/dev/null
    echo "Created DynamoDB table: $table"
    aws dynamodb wait table-exists --table-name "$table" --region "$AWS_REGION"
  fi
}

create_table "$SHELTERS_TABLE" "shelter_id"
create_table "$INCIDENTS_TABLE" "incident_id"
create_table "$RESERVATIONS_TABLE" "reservation_id"

if aws s3api head-bucket --bucket "$S3_BUCKET" 2>/dev/null; then
  echo "S3 bucket already exists or is accessible: $S3_BUCKET"
else
  if [[ "$AWS_REGION" == "us-east-1" ]]; then
    aws s3api create-bucket --bucket "$S3_BUCKET" --region "$AWS_REGION" >/dev/null
  else
    aws s3api create-bucket --bucket "$S3_BUCKET" --region "$AWS_REGION" \
      --create-bucket-configuration "LocationConstraint=$AWS_REGION" >/dev/null
  fi
  echo "Created S3 bucket: $S3_BUCKET"
fi

aws s3api put-public-access-block --bucket "$S3_BUCKET" \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$S3_BUCKET" \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-bucket-versioning --bucket "$S3_BUCKET" --versioning-configuration Status=Enabled

echo "AWS resources are ready. Configure the backend IAM policy and then run backend/seed_demo.py if you want illustrative sample shelter records."
