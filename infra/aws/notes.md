# Phase 2 — AWS Deployment Notes

Phase 1 runs entirely on Docker Compose locally (4 services).

## Target Architecture

```
Internet → ALB → ECS Service (coordinator FastAPI, N tasks)
                          ↓ HTTP
                   ECS Service (worker, M tasks)
                          ↓
                   ECS Task (sandbox, per-attempt Fargate task)
                          ↓
                   RDS Postgres (Multi-AZ)
                          ↓
                   ElastiCache Redis (ARQ task queue)
```

## Resources

| Resource | Service | Notes |
|---|---|---|
| VPC | VPC | 2 public + 2 private subnets |
| RDS | Postgres 16 | Multi-AZ, encrypted at rest |
| ECS Cluster | Fargate | Coordinator + worker services |
| ALB | ALB | HTTPS, path-based routing |
| ECR | ECR | coordinator, worker, sandbox images |
| ElastiCache | Redis 7 | ARQ queue (replace polling) |
| Secrets | Secrets Manager | DB password, API keys |
| X-Ray | OTEL | Replace OTLP exporter |

## Migration from Phase 1

1. Push images to ECR
2. Replace `DATABASE_URL` with RDS endpoint
3. `worker/sandbox.py`: replace `docker.from_env()` with `boto3 ecs.run_task()`
4. `worker/coordinator_client.py`: replace with ARQ job enqueue
5. `observer/summarizer.py`: add Bedrock streaming
6. Add SSE endpoint for live dashboard updates
7. Coordinator reaper: use ECS stop-task instead of docker.sock
