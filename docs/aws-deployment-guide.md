# AWS deployment guide — staged console walkthrough

This guide deploys the locally tested app in small checkpoints. It uses
Amazon Linux 2023, a private S3 uploads bucket, an EC2 IAM role, a custom VPC,
an Application Load Balancer (ALB), and an Auto Scaling group (ASG). It also
uses Amazon RDS for MySQL so every EC2 instance sees the same records.

**Cost warning:** the ALB, two EC2 instances, EBS, RDS, S3 requests/storage, and
data transfer can all cost money. A NAT Gateway can add substantial hourly
charges. Use the AWS Pricing Calculator, set a billing budget, use synthetic
records, and clean up after the demo. This guide deliberately uses public app
subnets with restrictive security groups to avoid a NAT Gateway for a small
capstone; private app subnets plus NAT/VPC endpoints are a stronger production
design.

## Before starting

1. Finish the Windows local setup and test the app using
   [`../README.md`](../README.md).
2. Sign in to the AWS Console with an account that can create networking,
   compute, storage, IAM and database resources. Use an IAM Identity Center
   user rather than the root user for daily work.
3. Choose one AWS Region close to the presentation location and keep all
   resources there. The examples use `ap-south-1`; change it consistently if
   needed.
4. Open **Billing and Cost Management → Budgets → Create budget**. Create a
   small monthly cost budget and email alert before deploying.
5. Decide whether to use RDS. It is recommended for the ALB/ASG deployment;
   a single MySQL server on one EC2 instance is cheaper in some cases, but is
   not a shared or highly available database and does not scale with the app.

## Stage 1 — custom VPC and network security

**Console:** **VPC → Your VPCs → Create VPC**. Create a VPC only, for example
`10.20.0.0/16`, with DNS resolution and DNS hostnames enabled.

Create subnets in two Availability Zones:

- Public subnet A: `10.20.1.0/24`
- Public subnet B: `10.20.2.0/24`
- Private database subnet A: `10.20.11.0/24`
- Private database subnet B: `10.20.12.0/24`

Then:

1. **VPC → Internet gateways → Create internet gateway**, name it, then attach
   it to the new VPC.
2. **VPC → Route tables → Create route table**, associate the two public
   subnets, and add `0.0.0.0/0 → Internet Gateway`. Keep the local VPC route.
   Enable auto-assign public IPv4 for the public subnets.
3. Create a separate route table for the database subnets. Do not add a route
   from the database subnets to the Internet Gateway. (For a future private app
   subnet, use a NAT Gateway or VPC endpoints for outbound AWS access.)
4. **VPC → Security groups → Create security group** and create:

   | Group | Inbound rules |
   |---|---|
   | `student-alb-sg` | TCP 80 from `0.0.0.0/0` for an HTTP-only classroom demo. Prefer TCP 443 from `0.0.0.0/0` after setting up ACM HTTPS. |
   | `student-app-sg` | TCP 8000 with source `student-alb-sg` only. No public SSH or direct public port 8000. |
   | `student-db-sg` | TCP 3306 with source `student-app-sg` only. |

   Keep default outbound access for this demo so instances can download
   packages and reach S3/Parameter Store. Restrict it further for production.
5. **VPC → Network ACLs** can remain at their default allow rules for this
   capstone; security groups are the primary stateful traffic controls here.

**Check point:** inspect **VPC → Route tables** and verify the public route
points to the attached Internet Gateway. An Internet Gateway attachment alone
does not make a subnet public; the route and public IP assignment are needed.

## Stage 2 — private S3 bucket and EC2 IAM role

### Create the file bucket

**Console:** **Amazon S3 → Buckets → Create bucket**.

1. Choose a globally unique name, for example `campusdesk-files-<unique-suffix>`.
2. Keep **Block all public access** enabled and acknowledge the warning.
3. Keep **Bucket owner enforced** object ownership and enable server-side
   encryption (SSE-S3 is sufficient for a demo).
4. Enable versioning if you want recovery from accidental overwrites; note
   that old object versions also consume storage.
5. Do not add a public bucket policy, public ACL, or wildcard CORS rule. The
   app sends files to S3 server-side and uses signed GET links, so browser
   bucket CORS is not needed.

### Create the role

**Console:** **IAM → Roles → Create role → AWS service → EC2**.

1. Name it `CampusDeskEC2Role`.
2. Attach `AmazonSSMManagedInstanceCore` so administrators can use Session
   Manager instead of opening SSH to the internet.
3. Add a customer-managed inline policy with the actual AWS account, region,
   bucket and parameter names substituted:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "UploadAndReadPrivateStudentFiles",
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::campusdesk-files-REPLACE_ME/students/*"
    },
    {
      "Sid": "ReadOnlyDeploymentArtifact",
      "Effect": "Allow",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::campusdesk-deploy-REPLACE_ME/releases/student-management.zip"
    },
    {
      "Sid": "ReadOnlyRuntimeParameters",
      "Effect": "Allow",
      "Action": "ssm:GetParameter",
      "Resource": [
        "arn:aws:ssm:ap-south-1:123456789012:parameter/student-management/prod/secret-key",
        "arn:aws:ssm:ap-south-1:123456789012:parameter/student-management/prod/db-password"
      ]
    },
    {
      "Sid": "DecryptSecureParameters",
      "Effect": "Allow",
      "Action": "kms:Decrypt",
      "Resource": "arn:aws:kms:ap-south-1:123456789012:key/REPLACE_WITH_PARAMETER_STORE_KEY_ID"
    }
  ]
}
```

Replace both bucket names, the example account/region values, and the KMS key
ARN used by Parameter Store (including the AWS-managed `alias/aws/ssm` key if
you selected its default encryption). If using a customer-managed KMS key,
make sure its key policy permits this role. Never grant broad `s3:*`, `ssm:*`,
or `kms:*` access for the project.

The role's trust relationship must allow `ec2.amazonaws.com`. Do not create
access keys for this role.

### Store runtime secrets

**Console:** **AWS Systems Manager → Parameter Store → Create parameter**.

Create two parameters with type **SecureString**:

| Name | Value |
|---|---|
| `/student-management/prod/secret-key` | A strong random Flask secret, generated locally. |
| `/student-management/prod/db-password` | The password for the MySQL app user you will create in the RDS stage. |

Use the same database password when creating the MySQL user. The deployment
script passes parameter *names*, not secret values, in instance user data. The
EC2 role retrieves/decrypts them at service startup.

## Stage 3 — MySQL database

**Console:** **Amazon RDS → Databases → Create database → Standard create →
MySQL**.

1. Choose a current supported MySQL version and a small burstable class that
   fits your account. Set an admin password and store it safely for setup.
2. Select the custom VPC. Create/select a DB subnet group containing both
   private database subnets.
3. Set **Public access: No** and attach `student-db-sg`.
4. For a cost-conscious demo, single-AZ can be selected; Multi-AZ improves
   resilience but costs more. Consider a short backup retention period for the
   presentation instance.
5. After RDS becomes **Available**, copy its endpoint from the database
   connectivity details. This hostname becomes `DB_HOST` in the launch
   template. Do not copy the `:3306` port into the host value.

Keep RDS private; do not make it publicly accessible. After the test EC2 from
the next stage is online, connect to it with **EC2 → Instances → Connect →
Session Manager**. Install a MySQL-compatible client on that instance:

```bash
sudo dnf install -y mariadb105
cd /opt/student-management
mysql --host=REPLACE_WITH_MYSQL_ENDPOINT --port=3306 --user=YOUR_RDS_ADMIN -p < database.sql
mysql --host=REPLACE_WITH_MYSQL_ENDPOINT --port=3306 --user=YOUR_RDS_ADMIN -p
```

In the interactive MySQL prompt, create the restricted application user. Enter
the same password you saved as the `/student-management/prod/db-password`
SecureString:

```sql
CREATE USER 'student_app'@'%' IDENTIFIED BY 'same-password-as-the-ssm-parameter';
GRANT SELECT, INSERT, UPDATE, DELETE ON student_management.* TO 'student_app'@'%';
```

Replace the placeholder with your password before submitting the statement.
`%` is acceptable only because the RDS security group restricts the network
source to `student-app-sg`. Avoid granting the app user schema-management
privileges. Close the MySQL session after the work.

For production, connect using TLS and configure `DB_SSL_CA` with the current
AWS RDS CA bundle. This beginner deploy script keeps `DB_SSL_CA` unset; do not
use it for regulated or sensitive institutional data without adding verified
database TLS.

## Stage 4 — package the tested app and launch one EC2 instance

### Create a deployment bucket and upload a clean artifact

**Console:** **Amazon S3 → Buckets → Create bucket**. Create a second private
bucket (for example `campusdesk-deploy-<unique-suffix>`), with Block Public
Access and encryption enabled.

In PowerShell, create a zip without `.env` or `.venv`:

```powershell
cd D:\cloud
Compress-Archive -Path app.py,config.py,requirements.txt,database.sql,services,templates,static,deploy -DestinationPath .\student-management.zip -Force
```

Upload it in **S3 → deployment bucket → Create folder `releases` → Upload**.
The final object key used in the example user data is
`releases/student-management.zip`. The IAM role needs `s3:GetObject` for this
artifact and the student upload prefix.

### Prepare launch user data

Open [`../deploy/user-data.sh`](../deploy/user-data.sh) in an editor. Replace
the bucket, region, database endpoint and SSM parameter path placeholders at
the top. These are configuration values only; do not put passwords or the
Flask secret in the file. The script assumes the standard Amazon Linux 2023
AMI, which includes AWS CLI v2.

### Create a Launch Template and test a single instance

**Console:** **EC2 → Launch Templates → Create launch template**.

1. Name it `CampusDeskAppTemplate`; choose the latest Amazon Linux 2023 AMI and
   a small burstable instance type supported in your Region.
2. Select `student-app-sg`; do not add a public SSH rule.
3. Attach `CampusDeskEC2Role` as the IAM instance profile.
4. Under **Advanced details → User data**, paste the updated contents of
   `deploy/user-data.sh`.
5. Under **Storage**, use an encrypted `gp3` EBS root volume (for example
   20 GiB). EBS volumes persist across reboot/stop-start, but an Auto Scaling
   replacement may delete its root disk. Keep application uploads in S3 and
   student records in MySQL, not on instance disks.
6. Create the template. Use **Launch instance from template** once, select a
   public subnet, enable a public IPv4 address, and attach
   `student-app-sg`.
7. Wait for cloud-init and systemd. Connect using **EC2 → Instances → Connect
   → Session Manager**, then check:

```bash
sudo systemctl status student-management
sudo journalctl -u student-management -n 100 --no-pager
curl -i http://127.0.0.1:8000/health
```

Cloud-init log:

```bash
sudo tail -n 150 /var/log/cloud-init-output.log
```

Use the EC2 console's private/public IP only for SSH-free administration; the
app port should not be opened to your workstation. Test database connectivity,
create the administrator once on the shared database, and confirm a student can
be added before continuing:

```bash
cd /opt/student-management
sudo -u studentapp .venv/bin/python deploy/run_server.py init-admin
```

The first-run command creates the default username `admin` and prints a unique,
strong generated password in the Session Manager terminal. Save it securely;
the password cannot be displayed again. This account is the primary
administrator and the only account allowed to create additional administrators
from the app's Admin accounts page. You do not need to create an admin
separately on every ASG instance because the `admins` table is shared.

## Stage 5 — Application Load Balancer

### Create target group

**Console:** **EC2 → Target Groups → Create target group**.

- Target type: **Instances**.
- Protocol / port: **HTTP : 8000**.
- VPC: the custom VPC.
- Health check protocol: HTTP; path: `/health`; success code: `200`.

Do not register a permanent instance manually; Auto Scaling will register
instances after its group is created.

### Create the ALB

**Console:** **EC2 → Load Balancers → Create load balancer → Application Load
Balancer**.

1. Scheme: **Internet-facing**, IP address type: IPv4.
2. Select the custom VPC and both public subnets in different Availability
   Zones.
3. Attach `student-alb-sg`.
4. Create an HTTP listener on port 80 forwarding to the target group.
5. For a presentation with synthetic data, the HTTP listener is acceptable.
   For real use, request/validate a DNS name, create an ACM certificate in the
   same Region, and add an HTTPS :443 listener; redirect port 80 to HTTPS.
6. Copy the ALB DNS name and open it only after the target is healthy.

The app's production cookie is marked Secure. The sample user data sets
`APP_ENV=demo` so a fake-data HTTP-only classroom ALB can be tested. Before
using `APP_ENV=production`, set up HTTPS and ACM, change the setting in user
data, create a new Launch Template version, and refresh the ASG.

## Stage 6 — Auto Scaling group with at least two instances

**Console:** **EC2 → Auto Scaling Groups → Create Auto Scaling group**.

1. Select `CampusDeskAppTemplate` and the latest tested template version.
2. Select the same VPC and both public app subnets (the app security group
   still permits inbound port 8000 only from `student-alb-sg`).
3. Attach the ALB target group at the load-balancing step.
4. Set desired capacity **2**, minimum **2**, maximum **3** for the demo.
   Ensure your account has instance quota and budget for two running instances.
5. Enable **ELB health checks** in addition to EC2 health checks and set a
   sensible health-check grace period (for example 300 seconds, because the
   bootstrap installs Python packages).
6. Create the group and wait until two healthy instances appear in the target
   group.
7. Add a **Target tracking scaling policy**, metric **Average CPU
   utilization**, target about 60%, with conservative scale-in behavior. For a
   short demo, minimum/desired capacity 2 is sufficient even without synthetic
   load.

Changing the application: upload a new zip, create a new Launch Template
version, then use **Auto Scaling group → Instance refresh** to replace
instances gradually. Do not edit a running instance as the deployment method.

## Stage 7 — EBS persistence demonstration

Each EC2 instance uses an encrypted EBS root volume, visible at **EC2 →
Instances → select instance → Storage** and **EC2 → Volumes**. To demonstrate
that EBS is persistent beyond a process restart:

1. Use a single test EC2 instance (not an ASG member) and create/attach a small
   encrypted `gp3` EBS data volume in the same Availability Zone.
2. Connect with Session Manager. **Check `lsblk` carefully**; never format the
   root disk or a volume that contains data.
3. For a verified, brand-new empty data volume only, format it and mount it:

```bash
lsblk -f
sudo mkfs -t xfs /dev/nvme1n1
sudo mkdir -p /mnt/student-demo
sudo mount /dev/nvme1n1 /mnt/student-demo
echo "EBS persistence demo" | sudo tee /mnt/student-demo/marker.txt
sudo cat /mnt/student-demo/marker.txt
```

The NVMe device name can differ; identify the new volume in `lsblk` before
running `mkfs`. Stop and start the instance (do not terminate it), reconnect,
mount the volume if needed, and show that the marker file remains. For a
permanent mount, use its UUID in `/etc/fstab` after testing the mount. Do not
attach this single-AZ demo volume to ASG instances. Multi-instance uploads
belong in S3; shared records belong in RDS.

## Stage 8 — validate the seven services and clean up

Use [`testing-checklist.md`](testing-checklist.md). Show these console pages in
the presentation:

- **EC2 → Instances / Launch Templates / Auto Scaling Groups**
- **S3 → bucket → Permissions / Objects**
- **IAM → Roles → CampusDeskEC2Role**
- **EC2 → Volumes**
- **VPC → Your VPCs / Subnets / Internet gateways / Route tables / Security groups**
- **EC2 → Load Balancers / Target Groups**
- **RDS → Databases** (optional shared database)

Before deleting resources, take presentation screenshots with account IDs,
public IPs, database endpoints, student email addresses, and file names hidden.
Then remove the ASG first, followed by ALB/target group, RDS, test EC2/EBS,
S3 objects/buckets, IAM policies/role, Parameter Store secrets, security
groups, and VPC networking. Empty versioned S3 buckets before deleting them.

## AWS Console troubleshooting

| Problem | First place to check |
|---|---|
| EC2 user data failed | **EC2 → Instances → Connect → Session Manager**; inspect `/var/log/cloud-init-output.log` and `journalctl -u student-management`. |
| `AccessDenied` from S3 | **IAM → Roles → CampusDeskEC2Role → Permissions**; compare resource ARNs and upload prefix. Check bucket name/region in the launch template. |
| Secret cannot be read | **Systems Manager → Parameter Store**; check exact parameter name, SecureString type, role `ssm:GetParameter`, and KMS key permissions if using a customer key. |
| ALB target is unhealthy | **EC2 → Target Groups → Targets**; verify app service, `/health`, port 8000, VPC and ALB-source security-group rule. |
| MySQL timeout | **RDS → Databases → Connectivity & security**; verify VPC/subnets and `student-db-sg` source is the app security group, port 3306. |
| Auto Scaling launches then replaces instances | **EC2 → Auto Scaling Groups → Activity** and instance cloud-init logs; first boot may exceed the grace period while pip installs packages. |
| Login is lost on HTTP | `APP_ENV=production` requires HTTPS Secure cookies. Set up ACM HTTPS; do not weaken cookie security for real data. |

## AWS references

- [VPC example for web and database servers](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-example-web-database-servers.html)
- [Plan a VPC](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-getting-started.html)
- [IAM roles for EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html)
- [Launch templates](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/launch-templates.html)
- [Create an Application Load Balancer](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/create-application-load-balancer.html)
- [Create an Auto Scaling group from a launch template](https://docs.aws.amazon.com/autoscaling/ec2/userguide/create-auto-scaling-group.html)
- [Amazon Linux 2023 Python](https://docs.aws.amazon.com/linux/al2023/ug/python.html)
- [AWS CLI v2 on Amazon Linux 2023](https://docs.aws.amazon.com/linux/al2023/ug/awscli2.html)
- [Create a MySQL RDS database](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_CreateDBInstance.html)
