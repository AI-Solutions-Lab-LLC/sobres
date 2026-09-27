# Resources of the hosted profile, in two tiers:
#
#   data     — artifact bucket, backup bucket, Firestore database. Always present;
#              deletion-protected unless `protect_data` is false.
#   compute  — service accounts, secret bindings, the Cloud Run service, the two
#              Cloud Run Jobs, their schedules. Present only while `deploy_compute`.
#
# Every resource carries app=sobres, profile=options-poc and env=<environment>;
# names derive from one prefix so a second environment is a variable, not a copy.

locals {
  prefix = "sobres-${var.environment}"
  labels = {
    app     = "sobres"
    profile = "options-poc"
    env     = var.environment
  }
  compute_count = var.deploy_compute ? 1 : 0
  port          = 8787
  runtime_env = {
    SOBRES_LOG_FORMAT      = "json"
    SOBRES_SECRETS_BACKEND = "gcp"
    SOBRES_GCP_PROJECT     = var.project
    SOBRES_GCP_REGION      = var.region
    SOBRES_CLOUD_ENV       = var.environment
    SOBRES_ARTIFACT_BUCKET = google_storage_bucket.artifacts.name
    SOBRES_BACKUP_BUCKET   = google_storage_bucket.backups.name
    SOBRES_FIRESTORE_DB    = google_firestore_database.main.name
    # The storage port opens the Firestore adapter from this URL: no local database, no volume.
    SOBRES_DB_URL = "firestore://${var.project}/${google_firestore_database.main.name}"
    # Managed sign-in (ADR 0001, 0018 D3): the hosted profile never uses the deployment
    # token. Who gets in is the allowlist; the browser key is public configuration.
    SOBRES_AUTH_BACKEND     = "firebase"
    SOBRES_AUTH_ALLOWLIST   = var.auth_allowlist
    SOBRES_FIREBASE_WEB_KEY = var.firebase_web_key
  }
  # Only the secrets the runtime consumes are bound; the value never appears here.
  runtime_secrets = {
    SOBRES_FRED_API_KEY      = var.secret_names.fred_api_key
    SOBRES_ALPACA_KEY_ID     = var.secret_names.alpaca_key_id
    SOBRES_ALPACA_SECRET_KEY = var.secret_names.alpaca_secret_key
  }
  # The web service alone signs browser sessions; the jobs never see this key.
  web_secrets = merge(local.runtime_secrets, {
    SOBRES_SESSION_SIGNING_KEY = var.secret_names.session_signing_key
  })
  service_apis = [
    "run.googleapis.com",
    "firestore.googleapis.com",
    "secretmanager.googleapis.com",
    "cloudscheduler.googleapis.com",
    "storage.googleapis.com",
    "identitytoolkit.googleapis.com", # Firebase Authentication / Identity Platform
  ]
}

data "google_project" "this" {
  project_id = var.project
}

resource "google_project_service" "apis" {
  for_each = toset(local.service_apis)

  project            = var.project
  service            = each.value
  disable_on_destroy = false
}

# ----------------------------------------------------------------------------
# Data tier
# ----------------------------------------------------------------------------

resource "google_storage_bucket" "artifacts" {
  name                        = "${var.project}-${local.prefix}-artifacts"
  project                     = var.project
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = !var.protect_data
  labels                      = local.labels

  versioning {
    enabled = true
  }
}

resource "google_storage_bucket" "backups" {
  name                        = "${var.project}-${local.prefix}-backups"
  project                     = var.project
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = !var.protect_data
  labels                      = local.labels

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      num_newer_versions = 30
    }
    action {
      type = "Delete"
    }
  }
}

resource "google_firestore_database" "main" {
  project                           = var.project
  name                              = local.prefix
  location_id                       = var.region
  type                              = "FIRESTORE_NATIVE"
  concurrency_mode                  = "OPTIMISTIC"
  app_engine_integration_mode       = "DISABLED"
  point_in_time_recovery_enablement = "POINT_IN_TIME_RECOVERY_ENABLED"
  delete_protection_state           = var.protect_data ? "DELETE_PROTECTION_ENABLED" : "DELETE_PROTECTION_DISABLED"
  deletion_policy                   = "DELETE"

  depends_on = [google_project_service.apis]
}

# Daily managed backups, 30 rolling days (the hosting notes' RPO of 24 h); the CLI's
# logical export to the backup bucket is the restore-into-a-fresh-namespace path.
resource "google_firestore_backup_schedule" "daily" {
  project   = var.project
  database  = google_firestore_database.main.name
  retention = "2592000s"

  daily_recurrence {}
}

# Composite indexes for every query the Firestore storage adapter runs
# (src/sobres/data/storage/adapters/firestore.py). Single-field indexes are automatic;
# a filter combined with an ordering on another field, or an ordering on two fields,
# needs one of these. The adapter and this list change together.
locals {
  firestore_indexes = {
    observation_series_date = {
      collection = "observation"
      fields     = [["provider", "ASCENDING"], ["dataset", "ASCENDING"], ["symbol", "ASCENDING"], ["date", "ASCENDING"]]
    }
    fetch_log_series_time = {
      collection = "fetch_log"
      fields     = [["provider", "ASCENDING"], ["dataset", "ASCENDING"], ["symbol", "ASCENDING"], ["fetched_at", "ASCENDING"]]
    }
    run_newest = {
      collection = "run"
      fields     = [["created_at", "DESCENDING"], ["id", "DESCENDING"]]
    }
    run_by_command_newest = {
      collection = "run"
      fields     = [["command", "ASCENDING"], ["created_at", "DESCENDING"], ["id", "DESCENDING"]]
    }
    job_newest = {
      collection = "job"
      fields     = [["created_at", "DESCENDING"], ["id", "DESCENDING"]]
    }
    job_by_state_newest = {
      collection = "job"
      fields     = [["state", "ASCENDING"], ["created_at", "DESCENDING"], ["id", "DESCENDING"]]
    }
    job_queue = {
      collection = "job"
      fields     = [["state", "ASCENDING"], ["created_at", "ASCENDING"], ["id", "ASCENDING"]]
    }
    trade_intent_newest = {
      collection = "trade_intent"
      fields     = [["created_at", "DESCENDING"], ["id", "DESCENDING"]]
    }
    trade_order_newest = {
      collection = "trade_order"
      fields     = [["updated_at", "DESCENDING"], ["id", "DESCENDING"]]
    }
    trade_order_by_intent = {
      collection = "trade_order"
      fields     = [["intent_id", "ASCENDING"], ["updated_at", "DESCENDING"], ["id", "DESCENDING"]]
    }
    trade_fill_oldest = {
      collection = "trade_fill"
      fields     = [["filled_at", "ASCENDING"], ["id", "ASCENDING"]]
    }
    trade_fill_by_symbol = {
      collection = "trade_fill"
      fields     = [["symbol", "ASCENDING"], ["filled_at", "ASCENDING"], ["id", "ASCENDING"]]
    }
  }
}

resource "google_firestore_index" "adapter" {
  for_each = local.firestore_indexes

  project     = var.project
  database    = google_firestore_database.main.name
  collection  = each.value.collection
  query_scope = "COLLECTION"

  dynamic "fields" {
    for_each = each.value.fields
    content {
      field_path = fields.value[0]
      order      = fields.value[1]
    }
  }
}

# ----------------------------------------------------------------------------
# Compute tier: identities
# ----------------------------------------------------------------------------

resource "google_service_account" "web" {
  count = local.compute_count

  project      = var.project
  account_id   = "${local.prefix}-web"
  display_name = "sobres ${var.environment} web service"
}

resource "google_service_account" "jobs" {
  count = local.compute_count

  project      = var.project
  account_id   = "${local.prefix}-jobs"
  display_name = "sobres ${var.environment} research jobs"
}

resource "google_service_account" "scheduler" {
  count = local.compute_count

  project      = var.project
  account_id   = "${local.prefix}-scheduler"
  display_name = "sobres ${var.environment} scheduler invoker"
}

resource "google_project_iam_member" "web_firestore" {
  count = local.compute_count

  project = var.project
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.web[0].email}"
}

resource "google_project_iam_member" "jobs_firestore" {
  count = local.compute_count

  project = var.project
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.jobs[0].email}"
}

resource "google_storage_bucket_iam_member" "web_artifacts" {
  count = local.compute_count

  bucket = google_storage_bucket.artifacts.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.web[0].email}"
}

resource "google_storage_bucket_iam_member" "jobs_artifacts" {
  count = local.compute_count

  bucket = google_storage_bucket.artifacts.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.jobs[0].email}"
}

resource "google_storage_bucket_iam_member" "jobs_backups" {
  count = local.compute_count

  bucket = google_storage_bucket.backups.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.jobs[0].email}"
}

# Secret containers exist before this module runs (`sobres secrets set`); the
# module reads them by name and grants access to exactly the consuming identity.
data "google_secret_manager_secret" "runtime" {
  for_each = var.deploy_compute ? local.web_secrets : {}

  project   = var.project
  secret_id = each.value
}

resource "google_secret_manager_secret_iam_member" "web" {
  for_each = var.deploy_compute ? local.web_secrets : {}

  project   = var.project
  secret_id = data.google_secret_manager_secret.runtime[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.web[0].email}"
}

resource "google_secret_manager_secret_iam_member" "jobs" {
  for_each = var.deploy_compute ? local.runtime_secrets : {}

  project   = var.project
  secret_id = data.google_secret_manager_secret.runtime[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.jobs[0].email}"
}

# ----------------------------------------------------------------------------
# Compute tier: the web service
# ----------------------------------------------------------------------------

resource "google_cloud_run_v2_service" "web" {
  count = local.compute_count

  project             = var.project
  name                = "${local.prefix}-web"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  labels              = local.labels
  deletion_protection = false

  template {
    service_account                  = google_service_account.web[0].email
    max_instance_request_concurrency = 8
    timeout                          = "60s"
    labels                           = local.labels

    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    containers {
      image = var.image
      args  = ["serve", "--host", "0.0.0.0", "--port", tostring(local.port)]

      ports {
        container_port = local.port
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle = true
      }

      dynamic "env" {
        for_each = local.runtime_env
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = local.web_secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }

      startup_probe {
        initial_delay_seconds = 5
        period_seconds        = 10
        failure_threshold     = 6
        timeout_seconds       = 5

        http_get {
          path = "/api/v1/health"
          port = local.port
        }
      }
    }
  }

  depends_on = [
    google_project_service.apis,
    google_secret_manager_secret_iam_member.web,
  ]
}

# The sign-in page must be reachable before anyone has a session, so transport-level
# access is open; every API route past /health and /auth enforces the application's
# own identity boundary (allowlisted, verified sign-in; signed HttpOnly cookie; CSRF).
# Nothing about the data is public: without a session the API answers 401.
resource "google_cloud_run_v2_service_iam_member" "public" {
  count = local.compute_count

  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.web[0].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ----------------------------------------------------------------------------
# Compute tier: bounded jobs and their schedules
# ----------------------------------------------------------------------------

locals {
  jobs = {
    scan = {
      args     = ["options", "scan"]
      schedule = var.scan_schedule
    }
    check = {
      args     = ["options", "check-deadlines"]
      schedule = var.check_schedule
    }
  }
  job_set = var.deploy_compute ? local.jobs : {}
}

resource "google_cloud_run_v2_job" "research" {
  for_each = local.job_set

  project             = var.project
  name                = "${local.prefix}-${each.key}"
  location            = var.region
  labels              = local.labels
  deletion_protection = false

  template {
    task_count  = 1
    parallelism = 1
    labels      = local.labels

    template {
      service_account = google_service_account.jobs[0].email
      timeout         = "1800s"
      max_retries     = 1

      containers {
        image = var.image
        args  = each.value.args

        resources {
          limits = {
            cpu    = "1"
            memory = "1Gi"
          }
        }

        dynamic "env" {
          for_each = local.runtime_env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = local.runtime_secrets
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value
                version = "latest"
              }
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.apis,
    google_secret_manager_secret_iam_member.jobs,
  ]
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_invokes" {
  for_each = local.job_set

  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_job.research[each.key].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler[0].email}"
}

resource "google_cloud_scheduler_job" "research" {
  for_each = local.job_set

  project     = var.project
  region      = var.region
  name        = "${local.prefix}-${each.key}"
  description = "sobres ${var.environment}: ${each.key} (exchange closures are checked by the worker, not the cron)"
  schedule    = each.value.schedule
  time_zone   = var.schedule_time_zone

  retry_config {
    retry_count = 1
  }

  http_target {
    http_method = "POST"
    uri         = "https://${var.region}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${data.google_project.this.number}/jobs/${google_cloud_run_v2_job.research[each.key].name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler[0].email
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_invokes]
}

# ----------------------------------------------------------------------------
# Budget alert: a notification, never a cap (OH9)
# ----------------------------------------------------------------------------

resource "google_billing_budget" "hosting" {
  count = var.billing_account == "" ? 0 : 1

  billing_account = var.billing_account
  display_name    = "${local.prefix} hosting (alerts are not caps)"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.budget_usd)
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.8
  }
  threshold_rules {
    threshold_percent = 1.0
  }
}
