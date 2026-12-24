# --- S3: audio (learner recordings + phrase prompts), private ---------------

resource "aws_s3_bucket" "media" {
  bucket        = "${local.name}-media-${local.account_id}-${var.aws_region}"
  force_destroy = true # lets `tofu destroy` remove a non-empty bucket
}

resource "aws_s3_bucket_public_access_block" "media" {
  bucket                  = aws_s3_bucket.media.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "media" {
  bucket = aws_s3_bucket.media.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "media" {
  bucket = aws_s3_bucket.media.id

  rule {
    id     = "expire-recordings"
    status = "Enabled"
    filter {
      prefix = "uploads/"
    }
    expiration {
      days = var.audio_retention_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# The browser uploads recordings straight to S3 with a presigned POST.
resource "aws_s3_bucket_cors_configuration" "media" {
  bucket = aws_s3_bucket.media.id

  cors_rule {
    allowed_methods = ["POST"]
    allowed_origins = ["https://${aws_cloudfront_distribution.main.domain_name}"]
    allowed_headers = ["*"]
    max_age_seconds = 3000
  }
}

# --- SQS: scoring job queue + dead-letter queue -------------------------------

resource "aws_sqs_queue" "dlq" {
  name                      = "${local.name}-scoring-dlq"
  message_retention_seconds = 1209600 # 14 days
}

resource "aws_sqs_queue" "scoring" {
  name                       = "${local.name}-scoring"
  visibility_timeout_seconds = 360 # > Celery task time limit (300s)
  receive_wait_time_seconds  = 20  # long polling
  message_retention_seconds  = 86400

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 5
  })
}
