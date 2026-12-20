terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # State is local for this project. For a shared setup you would use an S3
  # bucket with DynamoDB locking instead:
  # backend "s3" {
  #   bucket         = "my-terraform-state"
  #   key            = "k8s-delivery-pipeline/terraform.tfstate"
  #   region         = "me-south-1"
  #   dynamodb_table = "terraform-locks"
  #   encrypt        = true
  # }
}
