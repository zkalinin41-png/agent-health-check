# Security

## Secrets

Do not put API keys, IAM tokens, authorization keys, or customer messages into
git. The CLI reads secrets from environment variables named in the config.
`.env.example` lists the names only. A real `.env` is gitignored.

Golden sets are often real customer requests. Store them in a private place
if they contain personal data. The demo set in this repository is synthetic.

## Reports

HTML and JSON reports quote the agent reply and the golden request. Treat a
report as business data. The GitHub Action uploads the HTML as a workflow
artifact. Artifacts inherit the repository's access rules.

## TLS

GigaChat's hosts use a certificate chain that Python's default trust store
may not include. The official GigaChat docs tell you to install the Russian
trusted root CA. `verify_ssl: false` is available and is printed in the
report when it is on. Leave verification on unless you have a reason to
disable it, and prefer a `ca_bundle` path.

## Model answers are data

The optional judge sends the agent reply to another model. A reply can
contain text that tries to confuse that judge. Deterministic checks are
applied first and a judge cannot overturn a failed check. Keep the judge
off unless you want that extra call.

## Reporting a vulnerability

Open a private security advisory on GitHub for this repository, or email the
maintainers if you do not have permission to open one. Please do not file a
public issue that includes a working exploit, a secret, or customer content.

There is no bug bounty.
