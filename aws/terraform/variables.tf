variable "region" {
  type        = string
  description = "AWS region for the bucket and the Lambda."
}

variable "aws_profile" {
  type        = string
  default     = null
  description = "AWS CLI profile to use. Null uses the default credential chain."
}

variable "name_prefix" {
  type        = string
  default     = "omi-webhooks"
  description = "Prefix for resource names. The bucket also gets the account id appended."
}

variable "reserved_concurrency" {
  type        = number
  default     = -1
  description = "Max concurrent executions (cost guard against abuse of the public URL). -1 = unreserved. New accounts have a total limit of 10 and AWS requires 10 to stay unreserved, so only set this after the limit is raised."
}

variable "audio_to_glacier_days" {
  type        = number
  default     = 30
  description = "Days after which audio moves to Glacier Instant Retrieval. 0 disables the rule."
}

variable "budget_email" {
  type        = string
  default     = ""
  description = "If set, creates a monthly cost budget that emails this address at 80% of budget_usd."
}

variable "budget_usd" {
  type        = number
  default     = 10
  description = "Monthly budget in USD for the alert."
}
