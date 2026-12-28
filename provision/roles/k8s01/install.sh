#!/bin/bash
# k8s01: single-node k3s cluster running the company's line-of-business services, built by a contractor who has
# since left. API audit logging and Falco runtime detection are on; several cluster settings are deliberately unsafe.
. "$(dirname "$0")/../common/lib.sh"
C="$BW_BUNDLE/content"
K3S_VERSION=${K3S_VERSION:-v1.27.16+k3s1}

install -d /etc/rancher/k3s /var/log/k3s /etc/k3s
cat >/etc/k3s/audit-policy.yaml <<'CONF'
apiVersion: audit.k8s.io/v1
kind: Policy
omitStages: ["RequestReceived"]
rules:
  - level: None
    users: ["system:kube-proxy", "system:apiserver", "system:kube-scheduler", "system:kube-controller-manager"]
    verbs: ["watch", "get", "list"]
  - level: None
    nonResourceURLs: ["/healthz*", "/readyz*", "/livez*", "/metrics"]
  - level: Metadata
    resources:
      - group: ""
        resources: ["secrets", "configmaps", "serviceaccounts/token"]
  - level: RequestResponse
    resources:
      - group: ""
        resources: ["pods/exec", "pods/attach", "pods/portforward"]
  - level: Request
    verbs: ["create", "update", "patch", "delete"]
  - level: Metadata
CONF
# A static bearer token for the old CI pipeline, mapped straight to cluster-admin (system:masters).
( umask 077; echo "${K8S_STATIC_TOKEN},ci-deployer,1001,\"system:masters\"" >/etc/k3s/tokens.csv )
cat >/etc/rancher/k3s/config.yaml <<CONF
write-kubeconfig-mode: "0644"
cluster-domain: cluster.local
node-name: $BW_HOST
tls-san:
  - $BW_HOST_IP
  - $BW_HOST.$BW_AD_DOMAIN
disable:
  - traefik
kube-apiserver-arg:
  - anonymous-auth=true
  - token-auth-file=/etc/k3s/tokens.csv
  - audit-log-path=/var/log/k3s/audit.log
  - audit-policy-file=/etc/k3s/audit-policy.yaml
  - audit-log-maxage=30
  - audit-log-maxsize=200
kubelet-arg:
  - anonymous-auth=true
  - authorization-mode=AlwaysAllow
  - read-only-port=10255
CONF

if ! command -v k3s >/dev/null; then
  fetch https://get.k3s.io /tmp/k3s-install.sh
  INSTALL_K3S_VERSION="$K3S_VERSION" sh /tmp/k3s-install.sh
fi
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
for _ in $(seq 1 60); do kubectl get nodes 2>/dev/null | grep -q ' Ready' && break; sleep 5; done
kubectl get nodes

# Signing material the workloads mount: generated on the host so every range has unique keys.
T=$(mktemp -d)
openssl genrsa -out "$T/signing.key" 2048 2>/dev/null
openssl req -new -x509 -key "$T/signing.key" -days 730 -subj "/O=$BW_COMPANY_NAME/CN=$K8S_SIGNING_CN" -out "$T/signing.crt" 2>/dev/null
for ns in $K8S_NAMESPACES; do kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -; done
kubectl -n "$K8S_NS_DATA" create secret generic "$K8S_SIGNING_SECRET" --from-file=private.pem="$T/signing.key" \
  --from-file=certificate.pem="$T/signing.crt" --dry-run=client -o yaml | kubectl apply -f -
rm -rf "$T"

kubectl apply -f "$C/k8s/"
kubectl get pods -A || true

# kubeconfig left in the shared ops account's home, pointing at the cluster with cluster-admin.
H=/home/$BW_DEPLOY_USER
install -d -m 755 -o "$BW_DEPLOY_USER" -g "$BW_DEPLOY_USER" "$H/.kube"
sed "s/127.0.0.1/$BW_HOST_IP/" /etc/rancher/k3s/k3s.yaml >"$H/.kube/config"
chown "$BW_DEPLOY_USER:$BW_DEPLOY_USER" "$H/.kube/config" && chmod 644 "$H/.kube/config"

# ---------------------------------------------------------------- Falco runtime detection (best effort)
if ! command -v falco >/dev/null; then
  if fetch https://falco.org/repo/falcosecurity-packages.asc /tmp/falco.asc; then
    gpg --dearmor </tmp/falco.asc >/usr/share/keyrings/falco-archive-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/falco-archive-keyring.gpg] https://download.falco.org/packages/deb stable main" >/etc/apt/sources.list.d/falcosecurity.list
    apt_retry update || true
    FALCO_FRONTEND=noninteractive FALCO_DRIVER_CHOICE=modern_ebpf apt_install falco || log "WARNING: falco install failed"
  fi
fi
if command -v falco >/dev/null; then
  install -d /etc/falco/config.d
  cat >/etc/falco/config.d/battleworld.yaml <<'CONF'
json_output: true
json_include_output_property: true
file_output:
  enabled: true
  keep_alive: false
  filename: /var/log/falco.log
CONF
  systemctl enable falco-modern-bpf.service >/dev/null 2>&1 || true
  systemctl restart falco-modern-bpf.service 2>/dev/null || systemctl restart falco 2>/dev/null || log "WARNING: falco not running"
fi
