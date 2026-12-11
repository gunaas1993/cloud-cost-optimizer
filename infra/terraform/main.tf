# One EC2 instance runs the CCO and PostgreSQL containers (design 13).
# The default VPC is reused, so this stack creates no network resources.

data "aws_ssm_parameter" "ubuntu_ami" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}

resource "aws_security_group" "app" {
  name_prefix = "cco-app-"
  description = "CCO dashboard: HTTP only, no SSH"
  vpc_id      = data.aws_vpc.default.id

  # The operator's /32 by default. public_access opens it to everyone for the evaluation.
  ingress {
    description = var.public_access ? "HTTP from anyone (public evaluation)" : "HTTP from the operator"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = [var.public_access ? "0.0.0.0/0" : var.operator_cidr]
  }

  egress {
    description = "Package installs, GitHub, and AWS APIs"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_iam_role" "app" {
  name        = "cco-app-instance"
  description = "CCO instance: read-only scanner and SSM Session Manager"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "scanner_readonly" {
  name   = "cco-scanner-readonly"
  role   = aws_iam_role.app.id
  policy = file("${path.module}/policies/scanner-readonly.json")
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "app" {
  name = "cco-app-instance"
  role = aws_iam_role.app.name
}

resource "aws_instance" "app" {
  ami                         = nonsensitive(data.aws_ssm_parameter.ubuntu_ami.value)
  instance_type               = var.instance_type
  subnet_id                   = sort(data.aws_subnets.default.ids)[0]
  vpc_security_group_ids      = [aws_security_group.app.id]
  iam_instance_profile        = aws_iam_instance_profile.app.name
  associate_public_ip_address = true
  user_data_replace_on_change = true
  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    aws_region   = var.aws_region
    git_repo_url = var.git_repo_url
    git_ref      = var.git_ref

    live_demo_thresholds = var.live_demo_thresholds
  })

  # IMDSv2 only. Hop limit 2 lets the app container reach the instance role credentials.
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
    http_endpoint               = "enabled"
  }

  # Unlimited credits: T3 standard mode starts with no credits, which would throttle the
  # first-boot image build to the 20% baseline. Surplus use costs cents for this demo.
  credit_specification {
    cpu_credits = "unlimited"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    encrypted             = true
    delete_on_termination = true
  }

  tags = {
    Name = "cco-app"
  }

  # A newer Ubuntu image must not replace a running instance on the next apply.
  lifecycle {
    ignore_changes = [ami]
  }
}

# A fixed address, so the public DNS name in app_url survives a stop and start.
resource "aws_eip" "app" {
  domain   = "vpc"
  instance = aws_instance.app.id

  tags = {
    Name = "cco-app"
  }
}
