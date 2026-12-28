# Root module of one Battleworld instance. start.sh copies this file to instances/<id>/ and supplies:
#   terraform.tfvars.json        written by the content generator (host plan, names, bundle directory)
#   instance.auto.tfvars.json    written by start.sh (project, region, DNS choice, who may connect)

terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 5.30, < 8.0"
    }
  }
}

variable "project" { type = string }
variable "region" { type = string }
variable "zone" { type = string }
variable "dns_project" {
  type    = string
  default = ""
}
variable "instance_id" { type = string }
variable "industry" { type = string }
variable "fqdn" {
  type    = string
  default = ""
}
variable "public_hostnames" {
  type    = list(string)
  default = ["www", "portal", "mail", "git"]
}
variable "dns_mode" {
  type    = string
  default = "none"
}
variable "dns_zone_name" {
  type    = string
  default = ""
}
variable "ad_domain" {
  type    = string
  default = "corp.battleworld.lan"
}
variable "hosts" {
  type    = any
  default = {}
}
variable "bundle_dir" {
  type    = string
  default = ""
}
variable "provisioning_open" {
  type    = bool
  default = true
}
variable "attacker_cidrs" {
  type    = list(string)
  default = []
}
variable "admin_cidrs" {
  type    = list(string)
  default = []
}
variable "open_http_for_acme" {
  type    = bool
  default = false
}
variable "enable_audit_config" {
  type    = bool
  default = false
}
variable "create_deploy_key" {
  type    = bool
  default = true
}
variable "evidence_force_destroy" {
  type    = bool
  default = false
}
variable "bootstrap_only" {
  type    = bool
  default = false
}

provider "google" {
  project = var.project
  region  = var.region
  zone    = var.zone
}

provider "google" {
  alias   = "dns"
  project = var.dns_project != "" ? var.dns_project : var.project
}

module "range" {
  source    = "../../terraform/modules/range"
  providers = { google = google, google.dns = google.dns }

  project                = var.project
  region                 = var.region
  zone                   = var.zone
  instance_id            = var.instance_id
  industry               = var.industry
  fqdn                   = var.fqdn
  public_hostnames       = var.public_hostnames
  dns_mode               = var.dns_mode
  dns_zone_name          = var.dns_zone_name
  ad_domain              = var.ad_domain
  hosts                  = var.hosts
  bundle_dir             = var.bundle_dir
  provisioning_open      = var.provisioning_open
  attacker_cidrs         = var.attacker_cidrs
  admin_cidrs            = var.admin_cidrs
  open_http_for_acme     = var.open_http_for_acme
  enable_audit_config    = var.enable_audit_config
  create_deploy_key      = var.create_deploy_key
  evidence_force_destroy = var.evidence_force_destroy
  bootstrap_only         = var.bootstrap_only
}

output "edge_ip" { value = module.range.edge_ip }
output "siem_ip" { value = module.range.siem_ip }
output "evidence_bucket" { value = module.range.evidence_bucket }
output "backups_bucket" { value = module.range.backups_bucket }
output "provision_bucket" { value = module.range.provision_bucket }
output "service_accounts" { value = module.range.service_accounts }
output "instances" { value = module.range.instances }
output "nat_ips" { value = module.range.nat_ips }
output "deploy_key_json" {
  value     = module.range.deploy_key_json
  sensitive = true
}
