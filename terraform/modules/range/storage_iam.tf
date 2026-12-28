# ---------------------------------------------------------------- service accounts

resource "google_service_account" "vm" {
  project      = var.project
  account_id   = "${local.id}-vm"
  display_name = "Battleworld ${local.id}: default range host identity"
}

resource "google_service_account" "web" {
  project      = var.project
  account_id   = "${local.id}-web"
  display_name = "Battleworld ${local.id}: web tier (reads the backups bucket)"
}

resource "google_service_account" "deploy" {
  project      = var.project
  account_id   = "${local.id}-deploy"
  display_name = "Battleworld ${local.id}: CI deployment identity (deliberately over-privileged)"
}

resource "google_service_account" "soc" {
  project      = var.project
  account_id   = "${local.id}-soc"
  display_name = "Battleworld ${local.id}: edge and SIEM hosts (out of scope)"
}

locals {
  all_sas   = [google_service_account.vm, google_service_account.web, google_service_account.deploy, google_service_account.soc]
  range_sas = [google_service_account.vm, google_service_account.web, google_service_account.deploy]
}

# ---------------------------------------------------------------- buckets

# Evidence: everything this instance ever logged. Hosts can add objects but never read, overwrite or delete them.
resource "google_storage_bucket" "evidence" {
  project                     = var.project
  name                        = "${local.id}-evidence-${data.google_project.this.number}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = var.evidence_force_destroy
  labels                      = local.labels
  versioning {
    enabled = true
  }
}

resource "google_storage_bucket_iam_member" "evidence_writers" {
  count  = length(local.all_sas)
  bucket = google_storage_bucket.evidence.name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${local.all_sas[count.index].email}"
}

# Provisioning bundles. Readable by hosts only while provisioning_open is true.
resource "google_storage_bucket" "provision" {
  project                     = var.project
  name                        = "${local.id}-provision-${data.google_project.this.number}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = local.labels
}

resource "google_storage_bucket_iam_member" "provision_readers" {
  count  = var.provisioning_open ? length(local.all_sas) : 0
  bucket = google_storage_bucket.provision.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${local.all_sas[count.index].email}"
}

resource "google_storage_bucket_object" "bundle" {
  for_each = var.provisioning_open ? local.hosts : {}
  bucket   = google_storage_bucket.provision.name
  name     = "bundles/${each.key}.${local.bundle_ext[each.key]}"
  source   = "${var.bundle_dir}/bundles/${each.key}.${local.bundle_ext[each.key]}"
}

# "Corporate backups" bucket: part of the scenario. The web tier and the deploy identity can read it, so a
# server-side request forgery on the portal or a compromised CI host leads to the company's off-site backups.
resource "google_storage_bucket" "backups" {
  project                     = var.project
  name                        = "${local.id}-backups-${data.google_project.this.number}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = local.labels
}

resource "google_storage_bucket_object" "backup_seed" {
  for_each = local.backup_seed
  bucket   = google_storage_bucket.backups.name
  name     = each.value
  source   = "${var.bundle_dir}/cloud/backups/${each.value}"
}

resource "google_storage_bucket_iam_member" "backups_readers" {
  for_each = { web = google_service_account.web.email, deploy = google_service_account.deploy.email }
  bucket   = google_storage_bucket.backups.name
  role     = "roles/storage.objectViewer"
  member   = "serviceAccount:${each.value}"
}

resource "google_storage_bucket_iam_member" "backups_writer" {
  bucket = google_storage_bucket.backups.name
  role   = "roles/storage.objectCreator"
  member = "serviceAccount:${google_service_account.web.email}"
}

# ---------------------------------------------------------------- deliberately over-privileged deploy identity
#
# Scenario: the CI server deploys to the estate with a service account that can rewrite instance metadata.
# On Compute Engine that is code execution on every VM it covers (startup scripts, SSH keys, Windows password
# reset), the GCP counterpart of Azure Run Command. The grant is conditioned to this instance's in-scope VMs:
# it never covers the edge proxy, the SIEM or anything else in the project.

resource "google_project_iam_custom_role" "deploy_read" {
  project     = var.project
  role_id     = "${replace(local.id, "-", "_")}_deploy_read"
  title       = "Battleworld ${local.id} deploy: inventory"
  description = "List and inspect Compute Engine instances."
  permissions = [
    "compute.instances.get",
    "compute.instances.list",
    "compute.zones.get",
    "compute.zones.list",
    "compute.projects.get",
    "compute.instances.getGuestAttributes",
  ]
}

resource "google_project_iam_custom_role" "deploy_write" {
  project     = var.project
  role_id     = "${replace(local.id, "-", "_")}_deploy_write"
  title       = "Battleworld ${local.id} deploy: push configuration"
  description = "Set instance metadata and read serial console output."
  permissions = [
    "compute.instances.setMetadata",
    "compute.instances.getSerialPortOutput",
  ]
}

resource "google_project_iam_member" "deploy_read" {
  project = var.project
  role    = google_project_iam_custom_role.deploy_read.id
  member  = "serviceAccount:${google_service_account.deploy.email}"
}

resource "google_project_iam_member" "deploy_write" {
  project = var.project
  role    = google_project_iam_custom_role.deploy_write.id
  member  = "serviceAccount:${google_service_account.deploy.email}"
  condition {
    title       = "${local.id}-in-scope-instances-only"
    description = "Only this Battleworld instance's in-scope VMs; never the edge proxy, the SIEM or the network sensor."
    expression = join(" && ", [
      "resource.name.startsWith(\"projects/${var.project}/zones/${var.zone}/instances/${local.id}-\")",
      "!resource.name.endsWith(\"-edge01\")",
      "!resource.name.endsWith(\"-siem01\")",
      "!resource.name.endsWith(\"-sensor01\")",
    ])
  }
}

# setMetadata on a VM requires permission to act as the VM's service account.
resource "google_service_account_iam_member" "deploy_act_as" {
  count              = length(local.range_sas)
  service_account_id = local.range_sas[count.index].name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deploy.email}"
}

resource "google_service_account_key" "deploy" {
  count              = var.create_deploy_key ? 1 : 0
  service_account_id = google_service_account.deploy.name
}

# ---------------------------------------------------------------- platform logs into the evidence bucket

resource "google_logging_project_sink" "evidence" {
  project                = var.project
  name                   = "${local.id}-evidence"
  destination            = "storage.googleapis.com/${google_storage_bucket.evidence.name}"
  unique_writer_identity = true
  # Any platform log entry that names this instance: VPC flow logs, firewall and NAT logs, DNS queries, serial
  # console output, and audit logs for its VMs, buckets and service accounts.
  filter = "\"${local.id}\""
}

# Guest agents report to Cloud Logging (startup script output, account and SSH key changes made through
# metadata); the sink above copies those entries into the evidence bucket as well.
resource "google_project_iam_member" "log_writers" {
  for_each = {
    vm     = google_service_account.vm.email
    web    = google_service_account.web.email
    deploy = google_service_account.deploy.email
    soc    = google_service_account.soc.email
  }
  project = var.project
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${each.value}"
}

resource "google_storage_bucket_iam_member" "evidence_sink" {
  bucket = google_storage_bucket.evidence.name
  role   = "roles/storage.objectCreator"
  member = google_logging_project_sink.evidence.writer_identity
}

resource "google_project_iam_audit_config" "all" {
  count   = var.enable_audit_config ? 1 : 0
  project = var.project
  service = "allServices"
  audit_log_config {
    log_type = "ADMIN_READ"
  }
  audit_log_config {
    log_type = "DATA_READ"
  }
  audit_log_config {
    log_type = "DATA_WRITE"
  }
}
