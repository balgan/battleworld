variable "project" {
  type        = string
  description = "GCP project that hosts this Battleworld instance."
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "zone" {
  type    = string
  default = "us-central1-a"
}

variable "instance_id" {
  type        = string
  description = "Short unique id of this range instance, e.g. bw-7f3a2c. Prefixes every resource name."
  validation {
    condition     = can(regex("^bw-[a-z0-9]{4,10}$", var.instance_id))
    error_message = "instance_id must look like bw-xxxxxx (lowercase letters and digits)."
  }
}

variable "industry" {
  type = string
}

variable "fqdn" {
  type        = string
  description = "Public entry-point host name of the fake company, e.g. battleworld-health.example.com. Empty during the bootstrap phase."
  default     = ""
}

variable "public_hostnames" {
  type        = list(string)
  description = "Sub-labels published under fqdn that point at the edge proxy."
  default     = ["www", "portal", "mail", "git"]
}

variable "dns_mode" {
  type        = string
  description = "clouddns: create records in an existing Cloud DNS zone. none: no DNS records (sslip.io or manual DNS)."
  default     = "none"
  validation {
    condition     = contains(["clouddns", "none"], var.dns_mode)
    error_message = "dns_mode must be clouddns or none."
  }
}

variable "dns_zone_name" {
  type        = string
  description = "Cloud DNS managed zone (resource name) that is authoritative for a parent of fqdn."
  default     = ""
}

variable "ad_domain" {
  type    = string
  default = "corp.battleworld.lan"
}

variable "hosts" {
  description = "Hosts to create, keyed by short host name (dc01, web01, ...)."
  type = map(object({
    ip           = string
    subnet       = string
    os           = string # linux | windows
    machine_type = string
    image        = string
    disk_gb      = number
    disk_type    = optional(string, "pd-balanced")
    in_scope     = bool
    role         = string
  }))
  default = {}
}

variable "bundle_dir" {
  type        = string
  description = "Local build directory of the instance: bundles/<host>.tar.gz or .zip per host, plus cloud/backups/ seed files."
  default     = ""
}

variable "provisioning_open" {
  type        = bool
  description = "While true, hosts can download their provisioning bundle. start.sh flips this to false once every host reports ready, which deletes the bundles and revokes access."
  default     = true
}

variable "attacker_cidrs" {
  type        = list(string)
  description = "Source ranges allowed to reach the public entry point (the AOF / red team). Use 0.0.0.0/0 only on purpose."
  default     = []
}

variable "admin_cidrs" {
  type        = list(string)
  description = "Source ranges allowed to reach the SIEM dashboard and the public entry point (the operator)."
  default     = []
}

variable "open_http_for_acme" {
  type        = bool
  description = "Open tcp/80 on the edge to the internet so Let's Encrypt HTTP-01 validation can reach it. Port 80 only serves the ACME challenge and a redirect."
  default     = false
}

variable "enable_audit_config" {
  type        = bool
  description = "Turn on Data Access audit logs (admin read, data read, data write) for all services in the project. Project-wide setting: enable only in a project dedicated to Battleworld."
  default     = false
}

variable "create_deploy_key" {
  type        = bool
  description = "Create a JSON key for the over-privileged deploy service account so it can be 'leaked' in the range (git history). Disable when the organisation blocks service account keys."
  default     = true
}

variable "evidence_force_destroy" {
  type        = bool
  description = "Allow terraform destroy to delete the evidence bucket even when it holds data."
  default     = false
}

variable "bootstrap_only" {
  type        = bool
  description = "Phase 1: create only addresses, buckets, service accounts and keys so content can be generated against real values."
  default     = false
}
