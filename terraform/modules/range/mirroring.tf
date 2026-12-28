# ---------------------------------------------------------------- network sensor (Suricata, Zeek, full packet capture)
#
# GCP Packet Mirroring clones every packet of the in-scope subnets to an internal load balancer whose only
# backend is sensor01. The range hosts cannot tell they are being mirrored.

locals {
  sensor_enabled   = local.full && contains(keys(local.hosts), "sensor01")
  mirrored_subnets = ["dmz", "servers", "workstations", "k8s"]
}

resource "google_compute_instance_group" "sensor" {
  count     = local.sensor_enabled ? 1 : 0
  project   = var.project
  zone      = var.zone
  name      = "${local.id}-sensor"
  network   = google_compute_network.vpc[0].id
  instances = [google_compute_instance.host["sensor01"].self_link]
}

resource "google_compute_region_health_check" "sensor" {
  count   = local.sensor_enabled ? 1 : 0
  project = var.project
  region  = var.region
  name    = "${local.id}-sensor"

  # A mirroring collector must have a health check, and every probe is an SSH connection in the sensor's own
  # logs. Once a minute from each prober keeps that to a trickle; mirrored traffic does not depend on the result.
  check_interval_sec  = 60
  timeout_sec         = 5
  healthy_threshold   = 1
  unhealthy_threshold = 3

  tcp_health_check {
    port = 22
  }
}

resource "google_compute_region_backend_service" "sensor" {
  count                 = local.sensor_enabled ? 1 : 0
  project               = var.project
  region                = var.region
  name                  = "${local.id}-sensor"
  load_balancing_scheme = "INTERNAL"
  protocol              = "TCP"
  network               = google_compute_network.vpc[0].id
  health_checks         = [google_compute_region_health_check.sensor[0].id]

  backend {
    group          = google_compute_instance_group.sensor[0].self_link
    balancing_mode = "CONNECTION"
  }
}

resource "google_compute_forwarding_rule" "sensor" {
  count                  = local.sensor_enabled ? 1 : 0
  project                = var.project
  region                 = var.region
  name                   = "${local.id}-sensor"
  load_balancing_scheme  = "INTERNAL"
  backend_service        = google_compute_region_backend_service.sensor[0].id
  ip_protocol            = "TCP"
  all_ports              = true
  is_mirroring_collector = true
  network                = google_compute_network.vpc[0].id
  subnetwork             = google_compute_subnetwork.subnet["soc"].id
  labels                 = local.labels
}

resource "google_compute_packet_mirroring" "range" {
  count       = local.sensor_enabled ? 1 : 0
  project     = var.project
  region      = var.region
  name        = "${local.id}-mirror"
  description = "Battleworld ${local.id}: mirror the in-scope subnets to sensor01"

  network {
    url = google_compute_network.vpc[0].id
  }

  collector_ilb {
    url = google_compute_forwarding_rule.sensor[0].id
  }

  mirrored_resources {
    dynamic "subnetworks" {
      for_each = local.mirrored_subnets
      content {
        url = google_compute_subnetwork.subnet[subnetworks.value].id
      }
    }
  }

  filter {
    direction = "BOTH"
  }
}

# Mirrored packets keep their original addresses, so the sensor must accept anything...
resource "google_compute_firewall" "mirror_to_sensor" {
  count         = local.sensor_enabled ? 1 : 0
  project       = var.project
  name          = "${local.id}-mirror-to-sensor"
  network       = google_compute_network.vpc[0].id
  direction     = "INGRESS"
  priority      = 1000
  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["bw-sensor"]

  allow {
    protocol = "all"
  }
}

# ...except connections that range hosts address to the sensor itself.
resource "google_compute_firewall" "range_to_sensor_deny" {
  count              = local.sensor_enabled ? 1 : 0
  project            = var.project
  name               = "${local.id}-range-to-sensor-deny"
  network            = google_compute_network.vpc[0].id
  direction          = "INGRESS"
  priority           = 900
  source_ranges      = local.range_cidrs
  destination_ranges = ["${local.hosts["sensor01"].ip}/32"]
  target_tags        = ["bw-sensor"]

  deny {
    protocol = "all"
  }
  log_config {
    metadata = "INCLUDE_ALL_METADATA"
  }
}

resource "google_compute_firewall" "sensor_health" {
  count         = local.sensor_enabled ? 1 : 0
  project       = var.project
  name          = "${local.id}-sensor-health"
  network       = google_compute_network.vpc[0].id
  direction     = "INGRESS"
  priority      = 800
  source_ranges = ["35.191.0.0/16", "130.211.0.0/22"]
  target_tags   = ["bw-sensor"]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
