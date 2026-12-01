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
output "rds_admin_secret_arn" {

  value       = try(aws_db_instance.planner[0].master_user_secret[0].secret_arn, null)
  description = "ARN only, not a password. Never give this admin secret to the application role."

}
