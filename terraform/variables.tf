variable "project_name" {
  description = "Prefix used in the name of every resource."
  type        = string
  default     = "k8s-delivery-pipeline"
}

variable "aws_region" {
  description = "AWS region for the VPC and the image registry."
  type        = string
  default     = "me-south-1"
}

variable "vpc_cidr" {
  description = "CIDR block of the VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "app_port" {
  description = "Port the application container listens on."
  type        = number
  default     = 8000
}
