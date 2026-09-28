# Every variable is passed by the CLI from declared settings. None carries a
# credential: secret values are added by the operator with `sobres secrets set`
# and referenced here by name only (OH12).

variable "project" {
  description = "GCP project id (SOBRES_GCP_PROJECT). No default, by design."
  type        = string

  validation {
    condition     = length(var.project) > 0
    error_message = "project has no default: run `sobres config set gcp_project <id>`."
  }
}

variable "region" {
  description = "Region for Cloud Run, Firestore, Scheduler and the buckets (SOBRES_GCP_REGION)."
  type        = string

  validation {
    condition     = length(var.region) > 0
    error_message = "region has no default: run `sobres config set gcp_region us-central1`."
  }
}

variable "environment" {
  description = "Environment name; one Terraform state per environment (smoke or poc)."
  type        = string

  validation {
    condition     = contains(["smoke", "poc"], var.environment)
    error_message = "environment must be smoke or poc."
  }
}

variable "image" {
  description = "Container image pinned by digest (<repository>@sha256:<64 hex>). Required when compute is deployed."
  type        = string
  default     = ""

  validation {
    condition     = !var.deploy_compute || can(regex("@sha256:[0-9a-f]{64}$", var.image))
    error_message = "image must be pinned by digest (<repository>@sha256:<64 hex>) when deploy_compute is true."
  }
}

variable "deploy_compute" {
  description = "Create the service, jobs, schedules, service accounts and bindings. `destroy` sets this false to remove compute while data resources stay."
  type        = bool
  default     = true
}

variable "protect_data" {
  description = "Deletion protection on the buckets and the Firestore database. Only `destroy --include-data` turns it off, after a verified export."
  type        = bool
  default     = true
}

variable "secret_names" {
  description = "Secret Manager secret ids the runtime reads, by setting. Containers are created by `sobres secrets set`; this module binds and references them by name."
  type = object({
    fred_api_key        = string
    alpaca_key_id       = string
    alpaca_secret_key   = string
    massive_api_key     = string
    session_signing_key = string
  })
  default = {
    fred_api_key        = "sobres-api-key-fred-key"
    alpaca_key_id       = "sobres-api-key-alpaca-key"
    alpaca_secret_key   = "sobres-api-key-alpaca-secret"
    massive_api_key     = "sobres-api-key-massive-key" # stored for 0018; not bound to a runtime yet
    session_signing_key = "sobres-session-signing-key"
  }
}

variable "auth_allowlist" {
  description = "Who may sign in (SOBRES_AUTH_ALLOWLIST): comma-separated verified email addresses, each optionally :owner or :viewer. Configuration, not a credential; the CLI refuses to plan compute without it."
  type        = string
  default     = ""

  validation {
    condition     = !var.deploy_compute || length(trimspace(var.auth_allowlist)) > 0
    error_message = "auth_allowlist names nobody: run `sobres config set auth_allowlist you@example.com:owner`."
  }
}

variable "firebase_web_key" {
  description = "The Firebase web app's browser key (SOBRES_FIREBASE_WEB_KEY): public configuration that identifies the project to the sign-in SDK. Not a credential and not stored in Secret Manager."
  type        = string
  default     = ""

  validation {
    condition     = !var.deploy_compute || length(var.firebase_web_key) > 0
    error_message = "firebase_web_key is not set: run `sobres config set firebase_web_key <browser key>`."
  }
}

variable "scan_schedule" {
  description = "Cron for the daily research job, in `schedule_time_zone`, after the provider's documented end-of-day availability."
  type        = string
  default     = "30 22 * * 1-5"
}

variable "check_schedule" {
  description = "Cron for the hourly event/deadline check during weekday exchange hours."
  type        = string
  default     = "0 9-17 * * 1-5"
}

variable "schedule_time_zone" {
  description = "Time zone the schedules are expressed in."
  type        = string
  default     = "America/New_York"
}

variable "billing_account" {
  description = "Billing account id for the budget alert; empty creates no budget. Alerts are not spend caps."
  type        = string
  default     = ""
}

variable "budget_usd" {
  description = "Monthly hosting budget for the alert, in whole US dollars (market data is budgeted separately)."
  type        = number
  default     = 5
}
