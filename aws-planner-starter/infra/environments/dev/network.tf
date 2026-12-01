data "aws_availability_zones" "available" {
  state = "available"
}
resource "aws_vpc" "main" {

  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

}
resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}
resource "aws_subnet" "web" {

  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.42.1.0/24"
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = true

}
resource "aws_subnet" "db" {

  count                   = 2
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.42.${10 + count.index}.0/24"
  availability_zone       = data.aws_availability_zones.available.names[count.index]
  map_public_ip_on_launch = false

}
resource "aws_route_table" "web" {

  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

}
resource "aws_route_table_association" "web" {

  subnet_id      = aws_subnet.web.id
  route_table_id = aws_route_table.web.id

}
resource "aws_route_table" "db" {
  vpc_id = aws_vpc.main.id
}
resource "aws_route_table_association" "db" {

  count          = 2
  subnet_id      = aws_subnet.db[count.index].id
  route_table_id = aws_route_table.db.id

}
resource "aws_security_group" "web" {

  name_prefix = "${var.name}-web-"
  vpc_id      = aws_vpc.main.id
  description = "HTTPS only; SSM administration; no SSH or public Gunicorn port"

}
resource "aws_vpc_security_group_ingress_rule" "https" {

  for_each          = toset(var.https_cidrs)
  security_group_id = aws_security_group.web.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = each.value

}
resource "aws_vpc_security_group_egress_rule" "web" {

  security_group_id = aws_security_group.web.id
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"

}
resource "aws_security_group" "db" {

  name_prefix = "${var.name}-db-"
  vpc_id      = aws_vpc.main.id
  description = "PostgreSQL only from planner EC2 security group"

}
resource "aws_vpc_security_group_ingress_rule" "postgres" {

  security_group_id            = aws_security_group.db.id
  referenced_security_group_id = aws_security_group.web.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432

}
resource "aws_vpc_endpoint" "s3" {

  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.web.id, aws_route_table.db.id]

}
