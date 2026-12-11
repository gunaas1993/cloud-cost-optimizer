output "app_url" {
  description = "Dashboard and API: the Elastic IP's public DNS name."
  value       = "http://${aws_eip.app.public_dns}"
}

output "instance_id" {
  description = "For SSM Session Manager and scripts/deploy/redeploy.sh."
  value       = aws_instance.app.id
}

output "public_ip" {
  description = "The Elastic IP address."
  value       = aws_eip.app.public_ip
}
