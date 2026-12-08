resource "aws_s3_bucket" "data" {
  bucket        = "${local.bucket_prefix}-data"
  force_destroy = var.force_destroy_buckets
}

resource "aws_s3_bucket" "artifacts" {
  bucket        = "${local.bucket_prefix}-artifacts"
  force_destroy = var.force_destroy_buckets
}

resource "aws_s3_bucket" "monitor" {
  bucket        = "${local.bucket_prefix}-monitor"
  force_destroy = var.force_destroy_buckets
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "all" {
  for_each = local.buckets

  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "all" {
  for_each = local.buckets

  bucket = each.value.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    id     = "expire-generated-data"
    status = "Enabled"
    filter {}
    expiration {
      days = 90
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 3
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    id     = "expire-noncurrent-models"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 3
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "monitor" {
  bucket = aws_s3_bucket.monitor.id
  rule {
    id     = "expire-capture"
    status = "Enabled"
    filter {
      prefix = "capture/"
    }
    expiration {
      days = 30
    }
  }
  rule {
    id     = "expire-reports"
    status = "Enabled"
    filter {
      prefix = "reports/"
    }
    expiration {
      days = 90
    }
  }
  rule {
    id     = "abort-multipart"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 3
    }
  }
}

locals {
  buckets = {
    data      = aws_s3_bucket.data
    artifacts = aws_s3_bucket.artifacts
    monitor   = aws_s3_bucket.monitor
  }
}
