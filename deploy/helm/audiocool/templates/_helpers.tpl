{{/* Names and labels. */}}
{{- define "audiocool.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "audiocool.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "audiocool.selectorLabels" -}}
app.kubernetes.io/name: {{ include "audiocool.name" .root }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{/* Labels of everything the chart makes; call with (dict "root" $ "component" "server"). */}}
{{- define "audiocool.labels" -}}
{{ include "audiocool.selectorLabels" . }}
app.kubernetes.io/part-of: audiocool
app.kubernetes.io/version: {{ .root.Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version | replace "+" "_" }}
{{- with .root.Values.commonLabels }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{- define "audiocool.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- default (include "audiocool.fullname" .) .Values.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{/* Quoted, as every value given is, so that none can end its line and add a key of its own. */}}
{{- define "audiocool.image" -}}
{{- printf "%s:%s" .Values.image.repository .Values.image.tag | quote -}}
{{- end -}}

{{/* The Service people's requests come in by: the proxy's, or the server's where there is none. */}}
{{- define "audiocool.entrance" -}}
{{- if .Values.oauth2Proxy.enabled -}}
{{- printf "%s-oauth2-proxy" (include "audiocool.fullname" .) -}}
{{- else -}}
{{- include "audiocool.fullname" . -}}
{{- end -}}
{{- end -}}

{{/* The address people open AudioCool by: app.publicUrl, or the base of the proxy's
     redirectUrl, or the scheme and host. */}}
{{- define "audiocool.publicUrl" -}}
{{- if .Values.app.publicUrl -}}
{{- .Values.app.publicUrl -}}
{{- else if and .Values.oauth2Proxy.enabled .Values.oauth2Proxy.redirectUrl -}}
{{- trimSuffix "/oauth2/callback" .Values.oauth2Proxy.redirectUrl -}}
{{- else -}}
{{- printf "%s://%s" (ternary "https" "http" .Values.https) .Values.host -}}
{{- end -}}
{{- end -}}

{{/* "true" when the server verifies sign-ins (auth.oidc.issuerUrl is set), else empty. */}}
{{- define "audiocool.signIn" -}}
{{- if .Values.auth.oidc.issuerUrl -}}true{{- end -}}
{{- end -}}

{{/* Where the page's Sign out link goes: app.signOutUrl, or the proxy's sign-out, which ends the
     provider's session too (oauth2Proxy.endProviderSession) and then goes back to the page. */}}
{{- define "audiocool.signOutUrl" -}}
{{- if .Values.app.signOutUrl -}}
{{- .Values.app.signOutUrl -}}
{{- else if .Values.oauth2Proxy.enabled -}}
{{- printf "%s/oauth2/sign_out?rd=%%2F" (include "audiocool.publicUrl" .) -}}
{{- end -}}
{{- end -}}

{{/* The provider's end-session endpoint, which the proxy calls on sign-out with the person's ID
     token: oauth2Proxy.endSessionUrl, or Keycloak's under the issuer. */}}
{{- define "audiocool.endSessionUrl" -}}
{{- default (printf "%s/protocol/openid-connect/logout?id_token_hint={id_token}" .Values.auth.oidc.issuerUrl) .Values.oauth2Proxy.endSessionUrl -}}
{{- end -}}

{{/* The provider's keys from a ConfigMap (auth.oidc.jwksFile): the volume, and its mount. */}}
{{- define "audiocool.jwksVolume" -}}
{{- if .Values.auth.oidc.jwksFile.configMap }}
- name: provider-keys
  configMap:
    name: {{ .Values.auth.oidc.jwksFile.configMap }}
    items:
      - key: {{ .Values.auth.oidc.jwksFile.key }}
        path: jwks.json
{{- end }}
{{- end -}}

{{- define "audiocool.jwksMount" -}}
{{- if .Values.auth.oidc.jwksFile.configMap }}
- name: provider-keys
  mountPath: /etc/audiocool/provider-keys
  readOnly: true
{{- end }}
{{- end -}}

{{- define "audiocool.claim" -}}
{{- $p := index .root.Values.persistence .name -}}
{{- default (printf "%s-%s" (include "audiocool.fullname" .root) .name) $p.existingClaim -}}
{{- end -}}

{{/* What the models volume is to hold, as model_volume's arguments: parts, then --speech. */}}
{{- define "audiocool.modelArgs" -}}
{{- range .Values.models.parts }}
- {{ . | quote }}
{{- end }}
{{- range .Values.models.speech }}
- --speech
- {{ printf "%s@%s" .repo .revision | quote }}
{{- end }}
{{- end -}}

{{/* The models Job is named by a hash of its pod as rendered (templates/models-job.yaml) and of
     its own settings, so that anything that changes its pod, the image too, makes another Job (a
     Job's pod can't be changed) and the same values on an upgrade leave the one that ran alone.
     Its pod's annotations count as its pod has them, so the settings are hashed without them: a
     release without any keeps the name it had before there were any. */}}
{{- define "audiocool.modelsJobName" -}}
{{- $what := dict "args" (include "audiocool.modelArgs" .) "fill" (omit .Values.models.fill "podAnnotations") "pod" (include "audiocool.modelsPod" .) -}}
{{- printf "%s-models-%s" (include "audiocool.fullname" . | trunc 45 | trimSuffix "-") (toJson $what | sha256sum | trunc 8) -}}
{{- end -}}

{{- define "audiocool.podSecurityContext" -}}
{{- toYaml .Values.podSecurityContext -}}
{{- end -}}

{{- define "audiocool.securityContext" -}}
{{- toYaml .Values.securityContext -}}
{{- end -}}

{{/* The CA bundle for a provider with a private CA: the volume, and where it is mounted. */}}
{{- define "audiocool.caVolume" -}}
{{- if .Values.auth.oidc.caBundle.configMap }}
- name: provider-ca
  configMap:
    name: {{ .Values.auth.oidc.caBundle.configMap }}
    items:
      - key: {{ .Values.auth.oidc.caBundle.key }}
        path: ca.crt
{{- end }}
{{- end -}}

{{- define "audiocool.caMount" -}}
{{- if .Values.auth.oidc.caBundle.configMap }}
- name: provider-ca
  mountPath: /etc/audiocool/provider-ca
  readOnly: true
{{- end }}
{{- end -}}

{{- define "audiocool.caEnv" -}}
{{- if .Values.auth.oidc.caBundle.configMap }}
- name: SSL_CERT_FILE
  value: /etc/audiocool/provider-ca/ca.crt
{{- end }}
{{- end -}}

{{/* DNS, which every NetworkPolicy here lets out. */}}
{{- define "audiocool.dnsEgress" -}}
- to:
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: {{ .Values.networkPolicy.dns.namespace }}
      podSelector:
        matchLabels:
          {{- toYaml .Values.networkPolicy.dns.podLabels | nindent 10 }}
  ports:
    - {port: 53, protocol: UDP}
    - {port: 53, protocol: TCP}
{{- end -}}
