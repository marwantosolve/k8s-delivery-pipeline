# k8s-delivery-pipeline - the commands worth remembering.
# `make help` lists everything.

APP      := k8s-delivery-pipeline
IMAGE    := $(APP):local
NS       := default
MON_NS   := monitoring
VENV     := .venv
PY       := $(VENV)/bin/python
PIP      := $(VENV)/bin/pip
TOKEN    := change-me-demo-token

.DEFAULT_GOAL := help
.PHONY: help venv test run load smoke docker-build minikube-start deploy status logs \
        port-forward monitoring servicemonitor dashboard tf-init tf-validate tf-apply tf-destroy clean

help: ## show this list
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-16s %s\n", $$1, $$2}'

venv: ## create the virtualenv and install the app + test dependencies
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements-dev.txt

test: ## run the test suite
	$(PY) -m pytest

run: ## run the API locally on :8000
	APP_ENV=local LOG_LEVEL=INFO API_TOKEN=$(TOKEN) $(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

load: ## send 60s of mixed traffic at a locally running API
	$(PY) scripts/load.py --url http://127.0.0.1:8000 --token $(TOKEN) --duration 60

smoke: ## check a running API (make smoke URL=... TOKEN=...)
	./scripts/smoke-test.sh $${URL:-http://127.0.0.1:8000} $${TOKEN:-$(TOKEN)}

docker-build: ## build the image with your own Docker
	docker build -t $(IMAGE) .

minikube-start: ## start minikube with enough room, and metrics-server for the HPA
	minikube start --driver=docker --cpus=2 --memory=3072
	minikube addons enable metrics-server

deploy: ## build the image inside minikube and apply the manifests
	eval $$(minikube docker-env) && docker build -t $(IMAGE) .
	kubectl apply -f k8s/
	kubectl -n $(NS) rollout status deployment/$(APP) --timeout=180s
	kubectl -n $(NS) get pods,hpa,svc -l app=$(APP)

status: ## pods, service and autoscaler at a glance
	kubectl -n $(NS) get pods,svc,hpa -l app=$(APP) -o wide

logs: ## follow the app logs
	kubectl -n $(NS) logs -f deploy/$(APP) --tail=50

port-forward: ## reach the service on http://127.0.0.1:8080
	kubectl -n $(NS) port-forward svc/$(APP) 8080:80

monitoring: ## install Prometheus + Grafana (takes a few minutes)
	helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
	helm repo update
	helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
		-n $(MON_NS) --create-namespace -f monitoring/values.yaml --wait

servicemonitor: ## tell Prometheus to scrape the app
	kubectl apply -f monitoring/servicemonitor.yaml

dashboard: ## rebuild the dashboard ConfigMap from dashboard.json and load it into Grafana
	kubectl create configmap grafana-dashboard-$(APP) \
		--from-file=$(APP).json=monitoring/dashboard.json \
		--dry-run=client -o yaml \
		| kubectl -n $(MON_NS) apply -f -

tf-init: ## download the AWS provider
	terraform -chdir=terraform init

tf-validate: ## check the Terraform without touching AWS
	terraform -chdir=terraform validate
	terraform -chdir=terraform fmt -check -recursive

tf-apply: ## create the VPC, subnets, security group and ECR repository
	terraform -chdir=terraform apply

tf-destroy: ## remove everything Terraform created
	terraform -chdir=terraform destroy

clean: ## remove the virtualenv, caches and Terraform state
	rm -rf $(VENV) .pytest_cache reports
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf terraform/.terraform terraform/.terraform.lock.hcl
