locals {
  base = "${trimsuffix(aws_lambda_function_url.webhooks.function_url, "/")}/hook/${random_password.webhook_secret.result}"
}

output "bucket" {
  value = aws_s3_bucket.data.bucket
}

# Contain the secret: read with `terraform output -json omi_webhook_urls`.
output "omi_webhook_urls" {
  sensitive = true
  value = {
    memory      = "${local.base}/memory"
    transcript  = "${local.base}/transcript"
    audio       = "${local.base}/audio,60"
    day_summary = "${local.base}/day-summary"
  }
}
