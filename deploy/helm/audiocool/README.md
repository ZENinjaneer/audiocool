# AudioCool in Kubernetes

This chart runs AudioCool Desktop's server for several people: one server pod behind
[oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) and a sign-in provider such as
Keycloak, with its library, settings and models on volumes that outlive the release. A Job fills
the models volume once, every file checked, so the server never downloads in the cluster
([what the chart makes](../../../docs/deploy/install.md#what-the-chart-makes)).

## The shortest install

You need the server's image in your registry, a client and two groups at your provider, and a
Secret for the proxy ([what you need first](../../../docs/deploy/install.md#what-you-need-first)).
Replace every `example.com` below with yours: the chart refuses it, and a value it needs that is
missing or still an example stops the render with a message saying which.

```yaml
# my-values.yaml
image:
  repository: registry.example.com/audiocool/audiocool-desktop
  tag: 1.1.0-cpu
host: audiocool.example.com
auth:
  oidc:
    issuerUrl: https://sso.example.com/realms/example
    usersGroup: /audiocool-users
    adminsGroup: /audiocool-admins
oauth2Proxy:
  existingSecret: audiocool-oauth2-proxy
models:
  speech:
    - repo: nvidia/parakeet-tdt-0.6b-v3
      revision: 541d1f99c6b0c3cd0b11a95167540bb8edefd82b
ingress:
  enabled: true
  className: nginx
  annotations:
    nginx.ingress.kubernetes.io/proxy-body-size: "0"   # a meeting's recording is uploaded whole
  tls:
    - secretName: audiocool-tls
```

```sh
helm install audiocool deploy/helm/audiocool --namespace audiocool --create-namespace -f my-values.yaml
```

The server starts once the models Job ends
([check that it worked](../../../docs/deploy/install.md#check-that-it-worked)).

## The pages

- [Install](../../../docs/deploy/install.md), check and upgrade;
  [the values](../../../docs/deploy/values.md)
- [The models volume](../../../docs/deploy/models.md), [GPUs](../../../docs/deploy/gpus.md),
  [the way in](../../../docs/deploy/access.md), [Keycloak](../../../docs/deploy/keycloak.md)
- [Operations](../../../docs/deploy/operations.md): moving a library in, renaming the realm
- [Try it with kind](../../../docs/deploy/kind.md);
  [without the internet](../../../docs/deploy/airgap.md); [its tests](../../../docs/deploy/tests.md)
- [Every page](../../../docs/README.md); what was tested:
  [installing and hosting](../../../docs/evaluation/deployment.md),
  [GPUs](../../../docs/evaluation/gpu.md),
  [sign-in, teams and sharing](../../../docs/evaluation/teams.md)
