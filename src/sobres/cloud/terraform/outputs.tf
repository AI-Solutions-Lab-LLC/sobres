# Outputs feed the CLI (`deploy cloud-run apply` records them; `deploy cloud-run
# test` and `open --remote` read them). Nothing is retyped by hand, and no
# output is a secret value.

output "service_url" {
  description = "HTTPS URL of the web service, or null while compute is not deployed."
  value       = var.deploy_compute ? google_cloud_run_v2_service.web[0].uri : null
}

output "service_name" {
  description = "Cloud Run service name."
  value       = var.deploy_compute ? google_cloud_run_v2_service.web[0].name : null
}

output "job_names" {
  description = "Cloud Run Job names by role."
  value       = { for key, job in google_cloud_run_v2_job.research : key => job.name }
}

output "artifact_bucket" {
  description = "Immutable artifacts bucket."
  value       = google_storage_bucket.artifacts.name
}

output "backup_bucket" {
  description = "Consistent backups bucket."
  value       = google_storage_bucket.backups.name
}

output "firestore_database" {
  description = "Operational Firestore database name."
  value       = google_firestore_database.main.name
}

output "db_url" {
  description = "The storage URL the service and jobs open (SOBRES_DB_URL); an operator may point a local `sobres` at it with application-default credentials."
  value       = "firestore://${var.project}/${google_firestore_database.main.name}"
}

output "firestore_backup_schedule" {
  description = "Managed daily backup schedule of the database (30 days retained)."
  value       = google_firestore_backup_schedule.daily.name
}

output "secret_names" {
  description = "Secret Manager secret ids the runtime is bound to (names, never values)."
  value       = var.secret_names
}

output "service_accounts" {
  description = "Runtime identities by role."
  value = var.deploy_compute ? {
    web       = google_service_account.web[0].email
    jobs      = google_service_account.jobs[0].email
    scheduler = google_service_account.scheduler[0].email
  } : {}
}

output "sign_in" {
  description = "How the hosted site signs people in: the backend, the allowlist and the Firebase project the browser SDK talks to (never values)."
  value = var.deploy_compute ? {
    backend        = "firebase"
    allowlist      = var.auth_allowlist
    auth_domain    = "${var.project}.firebaseapp.com"
    authorize_host = trimprefix(google_cloud_run_v2_service.web[0].uri, "https://")
  } : null
}

output "image" {
  description = "The digest-pinned image the compute tier runs."
  value       = var.deploy_compute ? var.image : null
}
