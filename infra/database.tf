resource "random_password" "db" {
  length  = 32
  special = false
}

resource "random_password" "django_secret" {
  length  = 64
  special = false
}

resource "aws_db_subnet_group" "main" {
  name       = "${local.name}-db"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "main" {
  identifier             = "${local.name}-db"
  engine                 = "postgres"
  engine_version         = "16"
  instance_class         = var.db_instance_class
  allocated_storage      = 20
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = "apd"
  username               = "apd"
  password               = random_password.db.result
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false
  multi_az               = false # single AZ keeps cost down; enable for real workloads

  backup_retention_period = 1
  skip_final_snapshot     = true # demo environment; flip before holding real data
  deletion_protection     = false
  apply_immediately       = true
}

# Secrets are SSM SecureString parameters (free) read by ECS at task start.
resource "aws_ssm_parameter" "django_secret_key" {
  name  = "/${local.name}/django-secret-key"
  type  = "SecureString"
  value = random_password.django_secret.result
}

resource "aws_ssm_parameter" "database_url" {
  name  = "/${local.name}/database-url"
  type  = "SecureString"
  value = "postgres://${aws_db_instance.main.username}:${random_password.db.result}@${aws_db_instance.main.address}:5432/${aws_db_instance.main.db_name}?sslmode=require"
}
