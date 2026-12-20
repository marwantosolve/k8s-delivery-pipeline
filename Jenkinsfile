// Build -> test -> image -> ECR -> cluster, in that order, stopping at the
// first failure. The agent needs: python3, docker, terraform, kubectl and the
// aws CLI, plus AWS credentials that may push to ECR and nothing else.
pipeline {
  agent any

  parameters {
    booleanParam(name: 'PUSH_IMAGE', defaultValue: true, description: 'Push the built image to ECR')
    booleanParam(name: 'DEPLOY', defaultValue: true, description: 'Apply the manifests and wait for the rollout')
  }

  options {
    timestamps()
    timeout(time: 20, unit: 'MINUTES')
    buildDiscarder(logRotator(numToKeepStr: '10'))
  }

  environment {
    APP_NAME   = 'k8s-delivery-pipeline'
    IMAGE_TAG  = "build-${env.BUILD_NUMBER}"
    AWS_REGION = 'me-south-1'
    K8S_NS     = 'default'
  }

  stages {
    stage('Checkout') {
      steps {
        checkout scm
      }
    }

    stage('Install') {
      steps {
        sh 'python3 -m venv .venv'
        sh '.venv/bin/pip install --upgrade pip'
        sh '.venv/bin/pip install -r requirements-dev.txt'
      }
    }

    stage('Test') {
      steps {
        sh 'mkdir -p reports'
        sh '.venv/bin/pytest --junitxml=reports/junit.xml'
      }
      post {
        always {
          junit allowEmptyResults: true, testResults: 'reports/junit.xml'
        }
      }
    }

    stage('Validate') {
      steps {
        sh 'terraform -chdir=terraform init -backend=false -input=false'
        sh 'terraform -chdir=terraform validate'
        sh 'terraform -chdir=terraform fmt -check -recursive'
        sh 'kubectl apply --dry-run=client -f k8s/'
      }
    }

    stage('Build image') {
      steps {
        sh 'docker build -t "$APP_NAME:$IMAGE_TAG" -t "$APP_NAME:latest" .'
      }
    }

    stage('Push to ECR') {
      when { expression { params.PUSH_IMAGE } }
      steps {
        script {
          // The repository URL comes from Terraform, not from a hard-coded
          // account id, so nothing in this repo is tied to one AWS account.
          def ecr = sh(returnStdout: true, script: 'terraform -chdir=terraform output -raw ecr_repository_url').trim()
          if (!ecr) {
            error 'terraform output ecr_repository_url is empty: run terraform apply first'
          }
          env.ECR_REPO = ecr
        }
        // Single quotes: Groovy must not interpolate, bash does the work.
        sh '''
          set -eu
          registry="${ECR_REPO%%/*}"
          aws ecr get-login-password --region "$AWS_REGION" \
            | docker login --username AWS --password-stdin "$registry"
          docker tag "$APP_NAME:$IMAGE_TAG" "$ECR_REPO:$IMAGE_TAG"
          docker tag "$APP_NAME:$IMAGE_TAG" "$ECR_REPO:latest"
          docker push "$ECR_REPO:$IMAGE_TAG"
          docker push "$ECR_REPO:latest"
        '''
      }
    }

    stage('Deploy') {
      when { expression { params.DEPLOY } }
      steps {
        sh 'kubectl apply -f k8s/'
        script {
          def image = (params.PUSH_IMAGE && env.ECR_REPO) ? "${env.ECR_REPO}:${env.IMAGE_TAG}" : "${env.APP_NAME}:${env.IMAGE_TAG}"
          sh "kubectl -n ${env.K8S_NS} set image deployment/${env.APP_NAME} api=${image}"
        }
        sh 'kubectl -n "$K8S_NS" rollout status deployment/"$APP_NAME" --timeout=180s'
      }
    }

    stage('Smoke test') {
      when { expression { params.DEPLOY } }
      steps {
        // The runtime image has python but no curl, so the check runs in python.
        sh '''
          set -eu
          kubectl -n "$K8S_NS" exec deploy/"$APP_NAME" -- python -c \
            "import json, urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5)))"
          kubectl -n "$K8S_NS" exec deploy/"$APP_NAME" -- python -c \
            "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/metrics', timeout=5).read(200).decode())"
        '''
      }
    }
  }

  post {
    always {
      sh 'docker image prune -f || true'
    }
  }
}
