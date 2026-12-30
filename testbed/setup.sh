#!/bin/bash
# Real-cluster testbed: kind (Kubernetes 1.33) + Istio 1.27 + Online Boutique v0.10.3 + load generator.
# Run on a fresh Ubuntu 24.04 host with >= 32 vCPU (we used EC2 c7i.8xlarge). Takes ~10 minutes.
# Every command below is what was run for the results in docs/SOLUTION.md section 5.13.
set -euo pipefail
cd "$(dirname "$0")"

# --- tools
sudo apt-get install -y -q docker.io python3-venv
sudo usermod -aG docker "$USER"
curl -sLo /tmp/kind https://kind.sigs.k8s.io/dl/v0.29.0/kind-linux-amd64 && sudo install /tmp/kind /usr/local/bin/kind
curl -sLo /tmp/kubectl https://dl.k8s.io/release/v1.33.4/bin/linux/amd64/kubectl && sudo install /tmp/kubectl /usr/local/bin/kubectl
(cd /tmp && curl -sL https://istio.io/downloadIstio | ISTIO_VERSION=1.27.1 sh - && sudo install istio-1.27.1/bin/istioctl /usr/local/bin/)
sudo sysctl -w fs.inotify.max_user_watches=1048576 fs.inotify.max_user_instances=8192

# --- cluster: 1 control plane + 3 workers ("hosts" node-a/b/c, one zone each)
sg docker -c "kind create cluster --config kind.yaml --wait 180s"
# give each worker its own physical cores so a CPU hog on one node is a host-level fault
docker update --cpuset-cpus 0-3,16-19 gray-worker
docker update --cpuset-cpus 4-7,20-23 gray-worker2
docker update --cpuset-cpus 8-11,24-27 gray-worker3
docker update --cpuset-cpus 12-15,28-31 gray-control-plane
# large container logs so log rotation never truncates the sidecar access logs we stream; kubelet verbosity 2
# so its journal records container deaths
for n in gray-worker gray-worker2 gray-worker3; do
  docker exec $n sh -c 'printf "containerLogMaxSize: 1Gi\ncontainerLogMaxFiles: 3\n" >> /var/lib/kubelet/config.yaml; sed -i "s/^KUBELET_KUBEADM_ARGS=\"/&--v=2 /" /var/lib/kubelet/kubeadm-flags.env; systemctl restart kubelet'
done

# --- mesh with JSON access logs (both sides of every call, request id, W3C trace context, timings)
istioctl install -y -f istio.yaml

# --- application
kubectl create namespace ob
kubectl label namespace ob istio-injection=enabled
kubectl -n ob apply -f otel.yaml   # trace collector (tracing makes the apps propagate traceparent)
curl -sLo /tmp/ob.yaml https://raw.githubusercontent.com/GoogleCloudPlatform/microservices-demo/v0.10.3/release/kubernetes-manifests.yaml
kubectl -n ob apply -f /tmp/ob.yaml
kubectl -n ob delete deployment loadgenerator
kubectl -n ob delete service frontend-external
for d in frontend checkoutservice recommendationservice productcatalogservice shippingservice emailservice cartservice adservice; do
  kubectl -n ob set env deployment/$d ENABLE_TRACING=1 COLLECTOR_SERVICE_ADDR=opentelemetrycollector:4317 OTEL_SERVICE_NAME=$d
done
# (currency and payment are leaves; their v0.10.3 Node tracing code crashes, so tracing stays off there)
for d in frontend checkoutservice recommendationservice productcatalogservice shippingservice currencyservice paymentservice emailservice; do
  kubectl -n ob set resources deployment/$d -c server --limits=cpu=1,memory=512Mi --requests=cpu=100m,memory=64Mi
done
kubectl -n ob set resources deployment/cartservice -c server --limits=cpu=1,memory=512Mi --requests=cpu=100m,memory=128Mi
kubectl -n ob set resources deployment/adservice -c server --limits=cpu=1,memory=1Gi --requests=cpu=100m,memory=256Mi
kubectl -n ob scale deployment frontend productcatalogservice currencyservice --replicas=3
kubectl -n ob scale deployment cartservice recommendationservice shippingservice checkoutservice paymentservice emailservice adservice --replicas=2
kubectl -n ob rollout status deployment --timeout=600s

# --- load: one generator pod per node (each is an in-mesh observer), ~40 user requests/s each
kubectl -n ob create configmap loadgen --from-file=loadgen.py
i=0
for n in gray-worker gray-worker2 gray-worker3; do
  i=$((i + 1))
  cat <<EOF | kubectl -n ob apply -f -
apiVersion: apps/v1
kind: Deployment
metadata: {name: loadgen-$i}
spec:
  replicas: 1
  selector: {matchLabels: {app: loadgen, lg: "$i"}}
  template:
    metadata: {labels: {app: loadgen, lg: "$i"}}
    spec:
      nodeName: $n
      containers:
      - name: lg
        image: python:3.12-alpine
        command: ["python", "-u", "/app/loadgen.py"]
        env: [{name: RATE, value: "40"}, {name: THREADS, value: "16"}]
        volumeMounts: [{name: app, mountPath: /app}]
        resources: {requests: {cpu: 200m, memory: 64Mi}, limits: {cpu: "1", memory: 256Mi}}
      volumes: [{name: app, configMap: {name: loadgen}}]
EOF
done

# --- experiment (about 3.5 hours) and offline analysis
#   python testbed/run.py --out /data/real --calib 20 --healthy 30 --per-family 12 --train-per-family 1 --seed 11
#   python testbed/analyze.py --data /data/real --out results/real
#   python experiments/evaluate.py --records results/real/eval_records.jsonl --out results/real
