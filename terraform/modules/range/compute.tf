# ---------------------------------------------------------------- instances

locals {
  loader_linux   = file("${path.module}/../../../provision/linux/loader.sh")
  loader_windows = file("${path.module}/../../../provision/windows/loader.ps1")

  host_tags = { for k, v in local.hosts : k => compact([
    k == "edge01" ? "bw-edge" : "",
    k == "siem01" ? "bw-soc" : "",
    k == "sensor01" ? "bw-sensor" : "",
    v.in_scope ? "bw-range" : "",
    k == "dc01" ? "bw-dc" : "",
    "bw-${local.id}",
  ]) }
}

resource "google_compute_instance" "host" {
  for_each     = local.hosts
  project      = var.project
  zone         = var.zone
  name         = "${local.id}-${each.key}"
  machine_type = each.value.machine_type
  hostname     = "${each.key}.${var.ad_domain}"
  tags         = local.host_tags[each.key]
  labels       = merge(local.labels, { bw-host = each.key, bw-os = each.value.os })

  allow_stopping_for_update = true
  deletion_protection       = false

  boot_disk {
    auto_delete = true
    initialize_params {
      image = each.value.image
      size  = each.value.disk_gb
      type  = each.value.disk_type
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.subnet[each.value.subnet].id
    network_ip = each.value.ip

    dynamic "access_config" {
      for_each = contains(keys(local.public_ips), each.key) ? [1] : []
      content {
        nat_ip = local.public_ips[each.key]
      }
    }
  }

  service_account {
    email  = local.host_sa[each.key]
    scopes = ["cloud-platform"]
  }

  metadata = merge(
    {
      bw-instance-id          = local.id
      bw-host                 = each.key
      bw-provision-bucket     = google_storage_bucket.provision.name
      bw-bundle-object        = "bundles/${each.key}.${local.bundle_ext[each.key]}"
      bw-evidence-bucket      = google_storage_bucket.evidence.name
      enable-guest-attributes = "TRUE"
      # In-scope hosts use metadata SSH keys (so the over-privileged deploy identity is a real attack path);
      # the out-of-scope edge and SIEM use OS Login.
      enable-oslogin             = each.value.in_scope ? "FALSE" : "TRUE"
      serial-port-logging-enable = "TRUE"
    },
    each.value.os == "windows" ? {
      windows-startup-script-ps1 = local.loader_windows
      # Last log shipment when the host is stopped or the range is destroyed.
      windows-shutdown-script-ps1 = "if (Test-Path 'C:\\ProgramData\\Battleworld\\bin\\bw-ship-logs.ps1') { & 'C:\\ProgramData\\Battleworld\\bin\\bw-ship-logs.ps1' }"
    } : { startup-script = local.loader_linux },
  )

  # Bundles must be in the bucket before first boot; NAT must exist so hosts can fetch packages.
  depends_on = [
    google_storage_bucket_object.bundle,
    google_storage_bucket_iam_member.provision_readers,
    google_storage_bucket_iam_member.evidence_writers,
    google_compute_router_nat.nat,
  ]

  lifecycle {
    # The loader script and image are only meaningful at creation; never rebuild a live range host because they drift.
    ignore_changes = [metadata["startup-script"], metadata["windows-startup-script-ps1"], boot_disk[0].initialize_params[0].image]
  }
}
