output "app_url" {
  value       = "https://${aws_cloudfront_distribution.main.domain_name}"
  description = "Open this in a browser."
}

output "api_docs_url" {
  value = "https://${aws_cloudfront_distribution.main.domain_name}/api/docs/"
}

output "github_deploy_role_arn" {
  value       = aws_iam_role.github_deploy.arn
  description = "Set as the AWS_DEPLOY_ROLE_ARN repository variable in GitHub."
}

output "ecr_api_repository" {
  value = aws_ecr_repository.api.repository_url
}

output "ecr_web_repository" {
  value = aws_ecr_repository.web.repository_url
}

output "ecs_cluster" {
  value = aws_ecs_cluster.main.name
}

output "media_bucket" {
  value = aws_s3_bucket.media.bucket
}

output "scoring_queue_url" {
  value = aws_sqs_queue.scoring.url
}
