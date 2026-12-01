variable "region" {
  type    = string
  default = "us-east-1"
}
variable "name" {

  type    = string
  default = "planner-dev"
  validation {

    condition     = can(regex("^[a-z][a-z0-9-]{2,25}$", var.name))
    error_message = "Use 3-26 lowercase letters, digits or dashes, starting with a letter."

  }

}
variable "https_cidrs" {

  type        = list(string)
  default     = []
  description = "Start closed. Set trusted IPv4 CIDRs before a private smoke test; deliberately review public access later."
  validation {

    condition     = alltrue([for c in var.https_cidrs : can(cidrnetmask(c))])
    error_message = "Supply valid IPv4 CIDR blocks."

  }

}
variable "enable_rds" {

  type        = bool
  default     = false
  description = "Costs money when enabled. Requires a separately completed PostgreSQL application migration."

}
variable "postgres_migration_ready" {

  type        = bool
  default     = false
  description = "Explicit operator attestation; not proof that tests have run."

}
variable "db_engine_version" {

  type        = string
  default     = null
  description = "Choose and pin a supported PostgreSQL version before enabling RDS."

}
variable "alert_email" {
  type    = string
  default = null
}
