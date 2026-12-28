output "edge_ip" {
  value = google_compute_address.edge.address
}

output "siem_ip" {
  value = google_compute_address.siem.address
}

output "evidence_bucket" {
  value = google_storage_bucket.evidence.name
}

output "backups_bucket" {
  value = google_storage_bucket.backups.name
}

output "provision_bucket" {
  value = google_storage_bucket.provision.name
}

output "service_accounts" {
  value = {
    vm     = google_service_account.vm.email
    web    = google_service_account.web.email
    deploy = google_service_account.deploy.email
    soc    = google_service_account.soc.email
  }
}

output "deploy_key_json" {
  description = "JSON key of the over-privileged deploy identity (leaked inside the range on purpose). Empty when key creation is disabled."
  value       = var.create_deploy_key ? base64decode(google_service_account_key.deploy[0].private_key) : ""
  sensitive   = true
}

output "instances" {
  value = { for k, v in google_compute_instance.host : k => {
    name = v.name
    ip   = v.network_interface[0].network_ip
    zone = v.zone
  } }
}

output "nat_ips" {
  value = try(google_compute_router_nat.nat[0].nat_ips, [])
}
