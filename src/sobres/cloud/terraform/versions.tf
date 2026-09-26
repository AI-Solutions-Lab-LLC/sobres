# The hosted profile's root module (0018 D4a). Applied only through
# `sobres deploy cloud-run plan|apply|destroy` from a human's terminal; CI runs
# `terraform fmt -check` and `terraform validate` with no credentials and never applies.
#
# Remote state lives in the project's own bucket (created once by ./bootstrap);
# the CLI passes bucket and prefix with -backend-config and refuses local state.

terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }

  backend "gcs" {}
}

provider "google" {
  project = var.project
  region  = var.region
}
