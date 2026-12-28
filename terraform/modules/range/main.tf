terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source                = "hashicorp/google"
      version               = ">= 5.30, < 8.0"
      configuration_aliases = [google, google.dns]
    }
  }
}

locals {
  id     = var.instance_id
  full   = !var.bootstrap_only
  labels = { battleworld = var.instance_id, bw-industry = var.industry }

  subnets = {
    dmz          = "10.10.10.0/24"
    servers      = "10.10.20.0/24"
    workstations = "10.10.30.0/24"
    k8s          = "10.10.40.0/24"
    soc          = "10.10.90.0/24"
  }
  range_cidrs = [for k, v in local.subnets : v if k != "soc"]

  hosts         = local.full ? var.hosts : {}
  windows_hosts = { for k, v in local.hosts : k => v if v.os == "windows" }
  linux_hosts   = { for k, v in local.hosts : k => v if v.os == "linux" }

  # Which service account each host runs as.
  host_sa = { for k, v in local.hosts : k => (
    k == "web01" ? google_service_account.web.email :
    k == "dev01" ? google_service_account.deploy.email :
    contains(["edge01", "siem01", "sensor01"], k) ? google_service_account.soc.email :
    google_service_account.vm.email
  ) }

  bundle_ext  = { for k, v in local.hosts : k => (v.os == "windows" ? "zip" : "tar.gz") }
  public_ips  = { edge01 = google_compute_address.edge.address, siem01 = google_compute_address.siem.address }
  entry_cidrs = distinct(concat(var.attacker_cidrs, var.admin_cidrs))
  dns_enabled = local.full && var.dns_mode == "clouddns" && var.fqdn != ""
  # Inside the VPC the public names resolve straight to the edge proxy's internal address.
  split_horizon = local.full && var.fqdn != "" && contains(keys(local.hosts), "edge01")
  backup_seed   = local.full && var.bundle_dir != "" ? fileset("${var.bundle_dir}/cloud/backups", "**") : []
}

data "google_project" "this" {
  project_id = var.project
}
