output "vpc_id" {
  description = "ID of the created VPC."
  value       = aws_vpc.main.id
}

output "public_subnet_ids" {
  description = "IDs of the two public subnets."
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "IDs of the two private subnets (no route to the internet)."
  value       = aws_subnet.private[*].id
}

output "app_security_group_id" {
  description = "Security group that allows the app port from inside the VPC."
  value       = aws_security_group.app.id
}

output "ecr_repository_url" {
  description = "Push target for the Jenkins pipeline."
  value       = aws_ecr_repository.app.repository_url
}
