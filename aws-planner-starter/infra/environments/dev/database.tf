resource "aws_db_subnet_group" "planner" {

  count      = var.enable_rds ? 1 : 0
  name       = "${var.name}-db"
  subnet_ids = aws_subnet.db[*].id

}
resource "aws_db_instance" "planner" {

  count                               = var.enable_rds ? 1 : 0
  identifier                          = "${var.name}-postgres"
  engine                              = "postgres"
  engine_version                      = var.db_engine_version
  instance_class                      = "db.t4g.micro"
  allocated_storage                   = 20
  max_allocated_storage               = 50
  storage_type                        = "gp3"
  storage_encrypted                   = true
  db_name                             = "planner"
  username                            = "planner_owner"
  manage_master_user_password         = true
  db_subnet_group_name                = aws_db_subnet_group.planner[0].name
  vpc_security_group_ids              = [aws_security_group.db.id]
  publicly_accessible                 = false
  multi_az                            = false
  backup_retention_period             = 7
  deletion_protection                 = true
  skip_final_snapshot                 = false
  final_snapshot_identifier           = "${var.name}-final"
  copy_tags_to_snapshot               = true
  enabled_cloudwatch_logs_exports     = ["postgresql"]
  iam_database_authentication_enabled = true
  auto_minor_version_upgrade          = true
  apply_immediately                   = false
  lifecycle {

    prevent_destroy = true
    precondition {

      condition     = var.postgres_migration_ready && var.db_engine_version != null
      error_message = "Complete and test the PostgreSQL migration, then explicitly choose a supported engine version."

    }

  }
  # Master credentials are for controlled migration/admin work, not the runtime app.

}
