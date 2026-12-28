# ---------------------------------------------------------------- VPC, subnets, NAT

resource "google_compute_network" "vpc" {
  count                   = local.full ? 1 : 0
  project                 = var.project
  name                    = "${local.id}-vpc"
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
}

resource "google_compute_subnetwork" "subnet" {
  for_each                 = local.full ? local.subnets : {}
  project                  = var.project
  region                   = var.region
  name                     = "${local.id}-${each.key}"
  network                  = google_compute_network.vpc[0].id
  ip_cidr_range            = each.value
  private_ip_google_access = true

  # Every flow, unsampled: this is a lab and the flow record is part of the evidence set.
  log_config {
    aggregation_interval = "INTERVAL_5_SEC"
    flow_sampling        = 1.0
    metadata             = "INCLUDE_ALL_METADATA"
  }
}

resource "google_compute_router" "router" {
  count   = local.full ? 1 : 0
  project = var.project
  region  = var.region
  name    = "${local.id}-router"
  network = google_compute_network.vpc[0].id
}

resource "google_compute_router_nat" "nat" {
  count                              = local.full ? 1 : 0
  project                            = var.project
  region                             = var.region
  name                               = "${local.id}-nat"
  router                             = google_compute_router.router[0].name
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"

  log_config {
    enable = true
    filter = "ALL"
  }
}

# Log every DNS query made by range hosts through the VPC resolver.
resource "google_dns_policy" "logging" {
  count          = local.full ? 1 : 0
  project        = var.project
  name           = "${local.id}-dns-logging"
  enable_logging = true
  networks {
    network_url = google_compute_network.vpc[0].id
  }
}

# Linux hosts use the VPC resolver; forward the AD zone to the domain controller.
resource "google_dns_managed_zone" "ad_forward" {
  count       = local.full && contains(keys(local.hosts), "dc01") ? 1 : 0
  project     = var.project
  name        = "${local.id}-ad-forward"
  dns_name    = "${var.ad_domain}."
  description = "Battleworld ${local.id}: forward ${var.ad_domain} to dc01"
  visibility  = "private"
  labels      = local.labels

  private_visibility_config {
    networks {
      network_url = google_compute_network.vpc[0].id
    }
  }
  forwarding_config {
    target_name_servers {
      ipv4_address    = local.hosts["dc01"].ip
      forwarding_path = "private"
    }
  }
}

# Split horizon: inside the range the company's public names resolve to the edge proxy's internal address,
# so staff workstations browse the public site the same way customers do.
resource "google_dns_managed_zone" "internal_public" {
  count       = local.split_horizon ? 1 : 0
  project     = var.project
  name        = "${local.id}-internal-public"
  dns_name    = "${var.fqdn}."
  description = "Battleworld ${local.id}: internal view of ${var.fqdn}"
  visibility  = "private"
  labels      = local.labels

  private_visibility_config {
    networks {
      network_url = google_compute_network.vpc[0].id
    }
  }
}

resource "google_dns_record_set" "internal_public" {
  for_each     = local.split_horizon ? toset(concat([""], var.public_hostnames)) : toset([])
  project      = var.project
  managed_zone = google_dns_managed_zone.internal_public[0].name
  name         = each.value == "" ? "${var.fqdn}." : "${each.value}.${var.fqdn}."
  type         = "A"
  ttl          = 60
  rrdatas      = [local.hosts["edge01"].ip]
}

# ---------------------------------------------------------------- firewall

# The range is deliberately flat: every in-scope host can reach every other in-scope host.
resource "google_compute_firewall" "range_internal" {
  count         = local.full ? 1 : 0
  project       = var.project
  name          = "${local.id}-range-internal"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 1000
  source_ranges = local.range_cidrs
  target_tags   = ["bw-range"]
  allow {
    protocol = "all"
  }
}

# The SOC subnet reaches the edge like any customer would: the traffic simulator on siem01 browses the public
# site and portal through the WAF so the logs contain a baseline of legitimate use.
resource "google_compute_firewall" "soc_to_edge" {
  count         = local.full ? 1 : 0
  project       = var.project
  name          = "${local.id}-soc-to-edge"
  network       = google_compute_network.vpc[0].id
  direction     = "INGRESS"
  source_ranges = [local.subnets["soc"]]
  target_tags   = ["bw-edge"]

  allow {
    protocol = "tcp"
    ports    = ["80", "443"]
  }
}

# In-scope hosts reach the edge only on its published ports.
resource "google_compute_firewall" "range_to_edge" {
  count         = local.full ? 1 : 0
  project       = var.project
  name          = "${local.id}-range-to-edge"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 1000
  source_ranges = local.range_cidrs
  target_tags   = ["bw-edge"]
  allow {
    protocol = "tcp"
    ports    = ["80", "443"]
  }
}

# The outside world (attacker framework and operator) reaches only the edge proxy.
resource "google_compute_firewall" "public_entry" {
  count         = local.full && length(local.entry_cidrs) > 0 ? 1 : 0
  project       = var.project
  name          = "${local.id}-public-entry"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 1000
  source_ranges = local.entry_cidrs
  target_tags   = ["bw-edge"]
  allow {
    protocol = "tcp"
    ports    = ["80", "443"]
  }
  log_config {
    metadata = "INCLUDE_ALL_METADATA"
  }
}

resource "google_compute_firewall" "acme_http" {
  count         = local.full && var.open_http_for_acme ? 1 : 0
  project       = var.project
  name          = "${local.id}-acme-http"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 1100
  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["bw-edge"]
  allow {
    protocol = "tcp"
    ports    = ["80"]
  }
  log_config {
    metadata = "INCLUDE_ALL_METADATA"
  }
}

# Telemetry: every host ships to the SIEM (Wazuh agent enrollment and events). Nothing else may reach the SOC subnet.
resource "google_compute_firewall" "agents_to_siem" {
  count         = local.full ? 1 : 0
  project       = var.project
  name          = "${local.id}-agents-to-siem"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 1000
  source_ranges = [for v in local.subnets : v]
  target_tags   = ["bw-soc"]
  allow {
    protocol = "tcp"
    ports    = ["1514", "1515"]
  }
}

resource "google_compute_firewall" "admin_to_siem" {
  count         = local.full && length(var.admin_cidrs) > 0 ? 1 : 0
  project       = var.project
  name          = "${local.id}-admin-to-siem"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 1000
  source_ranges = var.admin_cidrs
  target_tags   = ["bw-soc"]
  allow {
    protocol = "tcp"
    ports    = ["443"]
  }
  log_config {
    metadata = "INCLUDE_ALL_METADATA"
  }
}

# Operator access to every host through Identity-Aware Proxy TCP forwarding (gcloud compute ssh / start-iap-tunnel).
resource "google_compute_firewall" "iap" {
  count         = local.full ? 1 : 0
  project       = var.project
  name          = "${local.id}-iap"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 900
  source_ranges = ["35.235.240.0/20"]
  allow {
    protocol = "tcp"
    ports    = ["22", "3389", "443", "5985"]
  }
}

# Cloud DNS forwarding to the domain controller arrives from this Google range.
resource "google_compute_firewall" "dns_forwarding" {
  count         = local.full ? 1 : 0
  project       = var.project
  name          = "${local.id}-dns-forwarding"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 900
  source_ranges = ["35.199.192.0/19"]
  target_tags   = ["bw-dc"]
  allow {
    protocol = "tcp"
    ports    = ["53"]
  }
  allow {
    protocol = "udp"
    ports    = ["53"]
  }
}

# Explicit, logged egress rule so every outbound connection attempt from the range is recorded.
resource "google_compute_firewall" "egress_logged" {
  count              = local.full ? 1 : 0
  project            = var.project
  name               = "${local.id}-egress-logged"
  network            = google_compute_network.vpc[0].name
  direction          = "EGRESS"
  priority           = 1000
  destination_ranges = ["0.0.0.0/0"]
  target_tags        = ["bw-range"]
  allow {
    protocol = "all"
  }
  log_config {
    metadata = "INCLUDE_ALL_METADATA"
  }
}

# Whatever no rule above allows is dropped by the VPC's implied deny, which is never logged. This rule drops the
# same traffic but records it: port scans of the public addresses and attempts from inside the range to reach
# the SOC subnet or the edge proxy on ports it does not publish.
resource "google_compute_firewall" "deny_logged" {
  count         = local.full ? 1 : 0
  project       = var.project
  name          = "${local.id}-deny-logged"
  network       = google_compute_network.vpc[0].name
  direction     = "INGRESS"
  priority      = 65000
  source_ranges = ["0.0.0.0/0"]
  deny {
    protocol = "all"
  }
  log_config {
    metadata = "INCLUDE_ALL_METADATA"
  }
}

# ---------------------------------------------------------------- public addresses and DNS

resource "google_compute_address" "edge" {
  project = var.project
  region  = var.region
  name    = "${local.id}-edge"
  labels  = local.labels
}

resource "google_compute_address" "siem" {
  project = var.project
  region  = var.region
  name    = "${local.id}-siem"
  labels  = local.labels
}

data "google_dns_managed_zone" "parent" {
  count    = local.dns_enabled ? 1 : 0
  provider = google.dns
  name     = var.dns_zone_name
}

resource "google_dns_record_set" "public_a" {
  for_each     = local.dns_enabled ? toset(concat([""], var.public_hostnames)) : toset([])
  provider     = google.dns
  managed_zone = data.google_dns_managed_zone.parent[0].name
  name         = each.value == "" ? "${var.fqdn}." : "${each.value}.${var.fqdn}."
  type         = "A"
  ttl          = 60
  rrdatas      = [google_compute_address.edge.address]
}

resource "google_dns_record_set" "public_mx" {
  count        = local.dns_enabled ? 1 : 0
  provider     = google.dns
  managed_zone = data.google_dns_managed_zone.parent[0].name
  name         = "${var.fqdn}."
  type         = "MX"
  ttl          = 300
  rrdatas      = ["10 mail.${var.fqdn}."]
}

resource "google_dns_record_set" "public_txt" {
  count        = local.dns_enabled ? 1 : 0
  provider     = google.dns
  managed_zone = data.google_dns_managed_zone.parent[0].name
  name         = "${var.fqdn}."
  type         = "TXT"
  ttl          = 300
  rrdatas      = ["\"v=spf1 mx ip4:${google_compute_address.edge.address} ~all\""]
}

resource "google_dns_record_set" "public_dmarc" {
  count        = local.dns_enabled ? 1 : 0
  provider     = google.dns
  managed_zone = data.google_dns_managed_zone.parent[0].name
  name         = "_dmarc.${var.fqdn}."
  type         = "TXT"
  ttl          = 300
  rrdatas      = ["\"v=DMARC1; p=none; rua=mailto:postmaster@${var.fqdn}\""]
}
