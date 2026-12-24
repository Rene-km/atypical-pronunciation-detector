# AWS infrastructure (OpenTofu / Terraform)

Everything runs in `eu-west-1`.

```
Browser ──HTTPS──► CloudFront ──HTTP──► ALB ──┬─ /api/*  ► ECS Fargate: api (Django/Gunicorn)
                                              └─ default ► ECS Fargate: web (Next.js)

api ──► SQS (apd-scoring, DLQ after 5 tries) ◄── ECS Fargate: worker (Celery + Wav2Vec 2.0)
api / worker ──► RDS PostgreSQL (private subnets)
Browser ──presigned POST──► S3 (private audio bucket);  worker/api read it via IAM role
GitHub Actions ──OIDC──► ECR push + ECS rollout (no stored AWS keys)
```

- Workers autoscale 1 → 3 on SQS queue depth (CloudWatch alarms + step scaling).
- No NAT gateway (saves ~$32/mo): tasks sit in public subnets with security
  groups that only allow the load balancer; the database is in private subnets.
- The ALB only accepts traffic from CloudFront's managed prefix list.
- Secrets (Django key, database URL) are SSM SecureString parameters.
- A monthly AWS Budget emails you at 50% actual and 100% forecast spend.

## Use

```bash
cd infra
cp terraform.tfvars.example terraform.tfvars   # set alert_email
tofu init
tofu plan -out=plan.tfplan                     # read it
tofu apply plan.tfplan                         # creates billable resources
```

Then push images by running the **Deploy to AWS** workflow in GitHub
(Actions tab), after setting the repo variable `AWS_DEPLOY_ROLE_ARN` to the
`github_deploy_role_arn` output. Until the first deploy the ECS tasks can't
start because ECR is empty.

## Tear down (stops all charges)

```bash
tofu destroy
```

Removes everything including the S3 bucket contents and the database (no final
snapshot).

## Approximate cost while running

| | USD / month |
|-|-|
| Worker task (1 vCPU, 4 GB), per task | ~42 |
| API task (0.5 vCPU, 1 GB) | ~18 |
| Web task (0.25 vCPU, 0.5 GB) | ~9 |
| Application Load Balancer | ~18 |
| RDS `db.t4g.micro` + 20 GB | ~15 |
| CloudFront, S3, SQS, SSM, logs | a few |

Roughly $110/month, i.e. about $3.70 per day for one worker. Destroy it when
you aren't using it.
