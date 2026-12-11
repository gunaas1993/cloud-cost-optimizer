variable "aws_region" {
  description = "The project's selected Region. The project blocks Regional resources everywhere else."
  type        = string
  default     = "eu-north-1"
}

variable "operator_cidr" {
  description = "The only network allowed to reach the dashboard, usually your public IP as a /32."
  type        = string

  validation {
    condition     = can(cidrhost(var.operator_cidr, 0)) && !endswith(var.operator_cidr, "/0")
    error_message = "operator_cidr must be a CIDR block such as 203.0.113.7/32, and never open to the internet (/0)."
  }
}

variable "public_access" {
  description = "Open port 80 to the whole internet, for evaluators, instead of operator_cidr only."
  type        = bool
  default     = false
}

variable "live_demo_thresholds" {
  description = "Loosen the rule thresholds (assumption A4) for a live demo with minutes-old resources."
  type        = bool
  default     = false
}

variable "git_repo_url" {
  description = "Public Git repository the instance clones and builds."
  type        = string
  default     = "https://github.com/gunaas1993/cloud-cost-optimizer.git"
}

variable "git_ref" {
  description = "Branch or tag to deploy."
  type        = string
  default     = "main"
}

variable "instance_type" {
  description = "Free plan eligible instance type with enough memory to build the image."
  type        = string
  default     = "t3.small"
}
