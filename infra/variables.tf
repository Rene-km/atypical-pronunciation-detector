variable "aws_region" {
  type    = string
  default = "eu-west-1"
}

variable "project" {
  type    = string
  default = "apd"
}

variable "alert_email" {
  type        = string
  description = "Where budget alerts are sent."
}

variable "monthly_budget_usd" {
  type        = number
  default     = 40
  description = "Alert when spend (before credits) is forecast to pass this."
}

variable "github_oidc_subject" {
  type        = string
  default     = "repo:Rene-km@40399945/atypical-pronunciation-detector@1354633710"
  description = <<-EOT
    Subject prefix of the repo allowed to deploy via GitHub Actions OIDC. Newer
    repos include immutable owner and repo IDs. Find it with:
    gh api repos/OWNER/REPO/actions/oidc/customization/sub --jq .sub_claim_prefix
  EOT
}

variable "image_tag" {
  type    = string
  default = "latest"
}

# --- Sizing (defaults keep cost low; see infra/README.md) -------------------

variable "api_cpu" {
  type    = number
  default = 512
}

variable "api_memory" {
  type    = number
  default = 1024
}

variable "web_cpu" {
  type    = number
  default = 256
}

variable "web_memory" {
  type    = number
  default = 512
}

variable "worker_cpu" {
  type    = number
  default = 1024
}

variable "worker_memory" {
  type        = number
  default     = 4096
  description = "PyTorch + Wav2Vec 2.0 need headroom; lower at your own risk."
}

variable "worker_min_count" {
  type    = number
  default = 1
}

variable "worker_max_count" {
  type    = number
  default = 3
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "audio_retention_days" {
  type        = number
  default     = 90
  description = "Learner recordings are deleted from S3 after this many days."
}
