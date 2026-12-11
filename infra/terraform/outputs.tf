output "app_url" {
  description = "Dashboard and API, reachable only from operator_cidr."
  value       = "http://${aws_instance.app.public_ip}"
}

output "instance_id" {
  description = "For SSM Session Manager and scripts/deploy/redeploy.sh."
  value       = aws_instance.app.id
}

output "public_ip" {
  description = "The instance's public IPv4 address."
  value       = aws_instance.app.public_ip
}
