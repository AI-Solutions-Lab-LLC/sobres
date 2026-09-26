# Bootstrap: the one resource that cannot live in remote state because it *is*
# the remote state — a versioned, private bucket named <project>-sobres-tfstate.
# Run once per project, from a terminal, with local state that is safe to
# discard afterwards (the bucket is found by name):
#
#   terraform -chdir=<this dir> init
#   terraform -chdir=<this dir> apply -var=project=<id> -var=region=<region>
#
# `sobres doctor --cloud` prints exactly that when the bucket is missing.

terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

variable "project" {
  description = "GCP project id (SOBRES_GCP_PROJECT). No default."
  type        = string
}

variable "region" {
  description = "Bucket location (SOBRES_GCP_REGION). No default."
  type        = string
}

provider "google" {
  project = var.project
  region  = var.region
}

resource "google_storage_bucket" "tfstate" {
  name                        = "${var.project}-sobres-tfstate"
  project                     = var.project
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  labels = {
    app     = "sobres"
    profile = "options-poc"
    purpose = "terraform-state"
  }

  versioning {
    enabled = true
  }

  lifecycle {
    prevent_destroy = true
  }
}

output "state_bucket" {
  description = "Pass to the root module as -backend-config=bucket=<value>; the CLI does this itself."
  value       = google_storage_bucket.tfstate.name
}
