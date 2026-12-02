output "instance_id" {
  value = aws_instance.web.id
}
output "public_ipv4" {
  value = aws_eip.web.public_ip
}
output "data_volume_id" {
  value = aws_ebs_volume.data.id
}
output "storage_buckets" {
  value = {
    for key, bucket in aws_s3_bucket.storage : key => bucket.id
  }
}
output "rds_endpoint" {
  value = try(aws_db_instance.planner[0].address, null)
}
output "rds_port" {
  value = try(aws_db_instance.planner[0].port, null)
}
output "rds_db_name" {
  value = try(aws_db_instance.planner[0].db_name, null)
}
output "rds_resource_id" {
  value       = try(aws_db_instance.planner[0].resource_id, null)
  description = "Resource id used in the rds-db:connect IAM policy ARN."
}
output "rds_admin_secret_arn" {

  value       = try(aws_db_instance.planner[0].master_user_secret[0].secret_arn, null)
  description = "ARN only, not a password. Never give this admin secret to the application role."

}
locals {

  site_domain      = var.site_domain != null && var.site_domain != "" ? var.site_domain : null
  sslip_hostname   = "${replace(aws_eip.web.public_ip, ".", "-")}.sslip.io"
  site_hostname_v  = coalesce(local.site_domain, local.sslip_hostname)
  redirect_hosts_v = local.site_domain == null ? [] : ["www.${local.site_domain}", local.sslip_hostname]

}
output "site_hostname" {
  value = local.site_hostname_v
}
output "site_url" {
  value = "https://${local.site_hostname_v}"
}
output "site_redirect_hosts" {
  value       = local.redirect_hosts_v
  description = "Alternate hostnames that redirect to site_hostname (e.g. www + the old sslip host)."
}
output "backups_bucket" {
  value = aws_s3_bucket.storage["backups"].id
}
output "releases_bucket" {
  value = aws_s3_bucket.storage["releases"].id
}
