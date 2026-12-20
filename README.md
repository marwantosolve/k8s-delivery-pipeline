# k8s-delivery-pipeline

A small FastAPI service taken all the way to a running deployment: Terraform builds
the AWS network and the image registry, a Jenkins pipeline builds and tests the image
and pushes it to ECR, Kubernetes runs it with a rolling update and an autoscaler, and
Prometheus and Grafana watch it.

It is deliberately small. Every file here can be read in a few minutes and explained
in an interview.

![Grafana dashboard](docs/screenshots/grafana-dashboard.png)

## Architecture

```
        git push
           |
           v
   +-----------------+       1. pytest             +----------------------+
   |     Jenkins     |---------------------------->|  app/ (FastAPI)      |
   |  Jenkinsfile    |                             |  health, tasks, /metrics
   |                 |       2. docker build       +----------------------+
   |                 |-----------+
   |                 |           v
   |                 |    image: k8s-delivery-pipeline:<tag>
   |                 |           |
   |                 |       3. docker push
   |                 |           v
   |                 |   +----------------+    (created by Terraform)
   |                 |   |  AWS ECR repo  |
   +-----------------+   +----------------+
           |                     ^
           | 4. kubectl apply    | image pull
           v                     |
   +----------------------------------------+
   |  Kubernetes (minikube locally)         |
   |                                        |
   |  Deployment (2 pods) -- Service :80    |
   |        |                               |
   |        +-- ConfigMap  (APP_ENV, ...)   |
   |        +-- Secret     (API_TOKEN)      |
   |        +-- HPA        (2..5 pods, CPU) |
   |        +-- probes     /health /ready   |
   |                                        |
   |  Prometheus --scrape /metrics--> pods  |
   |        |                               |
   |        v                               |
   |  Grafana dashboard                     |
   +----------------------------------------+

   Terraform also builds: VPC, 2 public subnets, 2 private subnets,
   internet gateway, security group. (Not needed for the minikube run,
   except ECR when you push a real image.)
```

## Run it locally, no Kubernetes

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
APP_ENV=local API_TOKEN=change-me-demo-token \
  uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000/docs>, and in a second terminal:

```bash
./scripts/smoke-test.sh http://127.0.0.1:8000 change-me-demo-token
python scripts/load.py --duration 60          # mixed traffic for the dashboard
```

## Run it on Kubernetes (minikube)

You need Docker, minikube, kubectl and helm.

```bash
# 1. cluster with room for Prometheus and Grafana, plus metrics-server for the HPA
make minikube-start

# 2. build the image inside minikube's Docker daemon and deploy
make deploy

# 3. reach the API
make port-forward          # then http://127.0.0.1:8080/docs
make smoke URL=http://127.0.0.1:8080

# 4. monitoring (5 to 10 minutes on a laptop)
make monitoring
make servicemonitor
make dashboard
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
#    Grafana: http://127.0.0.1:3000  (admin / admin)
#    Dashboard: "k8s-delivery-pipeline"

# 5. give the dashboard something to show, and watch the HPA react
kubectl -n default port-forward svc/k8s-delivery-pipeline 8080:80 &
python scripts/load.py --url http://127.0.0.1:8080 --duration 120 --workers 8
kubectl get hpa -w
```

## The AWS side (Terraform)

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply      # VPC, subnets, security group, ECR repository
terraform output ecr_repository_url
```

Nothing here costs money while idle: there are no NAT gateways, no EC2 instances and
no load balancers, and the ECR lifecycle policy keeps the last 10 images.

## The pipeline (Jenkinsfile)

Stages, in order, stopping at the first failure:

| Stage | What it does |
| --- | --- |
| Checkout | pulls the commit that triggered the build |
| Install | creates a venv and installs `requirements-dev.txt` |
| Test | `pytest`, publishing a JUnit report |
| Validate | `terraform init -backend=false`, `terraform validate`, `terraform fmt -check`, `kubectl apply --dry-run=client` |
| Build image | `docker build` with the commit's build number as the tag |
| Push to ECR | `aws ecr get-login-password`, tag, push `build-N` and `latest` |
| Deploy | `kubectl apply -f k8s/`, `kubectl set image`, `kubectl rollout status` |
| Smoke test | runs `/health` and `/metrics` checks inside the running pod |

The ECR repository URL is read from `terraform output`, not hard-coded, so the
Jenkinsfile works in any AWS account. The agent needs python3, docker, terraform,
kubectl and the aws CLI, with credentials that can push to ECR.

Set `PUSH_IMAGE=false` to build only, or `DEPLOY=false` to stop before touching the
cluster.

## Files

```
app/main.py                     the service: config from env, 4 metrics, 6 endpoints
app/__init__.py                 makes app a package
tests/test_api.py               9 tests: auth, CRUD, 404, 422, the task limit, metrics
tests/conftest.py               sets the test environment before the app is imported
requirements.txt                runtime dependencies, pinned
requirements-dev.txt            plus pytest and httpx
Dockerfile                      two stages: build the deps, then copy them into a slim image
.dockerignore                   keeps the build context small
k8s/deployment.yaml             2 replicas, probes, resources, security context, /tmp volume
k8s/service.yaml                ClusterIP, port 80 to the container's 8000
k8s/configmap.yaml              non-secret settings
k8s/secret.yaml                 the API token (see the note in the file: not for real secrets)
k8s/hpa.yaml                    2 to 5 pods on 70% CPU
monitoring/servicemonitor.yaml  tells the Prometheus Operator to scrape /metrics
monitoring/values.yaml          kube-prometheus-stack values, trimmed for a laptop
monitoring/dashboard.json       the Grafana dashboard (8 panels)
monitoring/grafana-dashboard.yaml  the same dashboard as a labelled ConfigMap
monitoring/prometheus-scrape-example.yml  the scrape config for a plain Prometheus
terraform/main.tf               VPC, subnets, routes, security group, ECR, lifecycle policy
terraform/variables.tf          region, CIDR, port
terraform/outputs.tf            VPC, subnet, security group and ECR outputs
Jenkinsfile                     the pipeline described above
Makefile                        every command above, `make help` lists them
scripts/load.py                 standard-library load generator with a realistic mix
scripts/smoke-test.sh           endpoint-by-endpoint check with pass/fail output
.github/workflows/ci.yml        tests, formatting and manifest checks on every push
```

## Endpoints

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | liveness probe |
| GET | `/ready` | readiness probe |
| GET | `/api/tasks` | list, newest first, `?limit=` |
| POST | `/api/tasks` | needs `X-API-Token`; 409 when `MAX_TASKS` is reached |
| GET | `/api/tasks/{id}` | 404 when unknown |
| DELETE | `/api/tasks/{id}` | needs `X-API-Token` |
| GET | `/api/stats` | counts |
| GET | `/metrics` | Prometheus format |

## Notes and limits

- Tasks live in memory. Restarting a pod empties them. This project is about delivery,
  not persistence.
- `k8s/secret.yaml` holds the token in git on purpose, because it is a demo token.
  A real setup uses Sealed Secrets, External Secrets or SOPS. A Kubernetes Secret is
  base64, not encryption.
- The private subnets have no route to the internet, so there is no NAT gateway and
  nothing to pay for while the project is idle. Add NAT only if you need egress.
- The HPA needs `metrics-server` (`minikube addons enable metrics-server`) and takes a
  minute or two to report CPU.
- The Grafana dashboard's "ready replicas" panel needs kube-state-metrics, which comes
  with kube-prometheus-stack. Run the app outside Kubernetes and that panel stays empty.
- Grafana's admin password in `monitoring/values.yaml` is `admin`. Change it.
- The image is built inside minikube's Docker daemon, so the Deployment uses
  `imagePullPolicy: IfNotPresent` and no registry. Push to ECR and change the image
  name when you want a real registry.
