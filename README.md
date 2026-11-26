# CampusDesk — Student Management System on AWS

A beginner-friendly B.Tech AWS capstone: a responsive Flask/MySQL student
directory with administrator sign-in, CRUD, search, a dashboard, and private
Amazon S3 file uploads.

> **Build and test locally first.** The AWS guide is a manual, staged deployment
> guide; it does not create resources or incur charges automatically.

## What is included

- Login, dashboard, add/edit student, searchable directory, student details,
document upload, and primary-admin account management pages.
- Parameterized MySQL queries, hashed administrator passwords, CSRF-protected
  forms, unique student roll numbers/emails, and upload limits.
- Private S3 uploads with short-lived presigned download links. AWS credentials
  come from the normal SDK provider chain (an EC2 instance role in AWS).
- `deploy/user-data.sh` and `deploy/run_server.py` to install and launch the app
  on Amazon Linux 2023 using systemd and Gunicorn.
- An AWS architecture image, staged console walkthrough, test checklist, and
  presentation outline in [`docs/`](docs/).
- Deliverables: [architecture diagram](docs/aws-architecture.svg),
  [AWS deployment guide](docs/aws-deployment-guide.md),
  [test checklist](docs/testing-checklist.md), and
  [presentation outline](docs/presentation-outline.md).

## Project layout

```text
app.py
config.py
requirements.txt
requirements-dev.txt
database.sql
.env.example
README.md
services/
  s3_service.py
templates/
  base.html
  login.html
  dashboard.html
  add_student.html
  students.html
  edit_student.html
  student_details.html
  upload_documents.html
  admin_accounts.html
  error.html
static/
  css/style.css
  js/script.js
deploy/
  run_server.py
  user-data.sh
docs/
  aws-architecture.svg
  aws-deployment-guide.md
  testing-checklist.md
  presentation-outline.md
tests/
  test_app.py
```

## Local setup — Windows PowerShell

### 1. Install prerequisites

- Python 3.9 or newer.
- MySQL Community Server 8.0.16 or newer (MySQL Installer for Windows is a
  straightforward beginner option).

During MySQL installation, create or note the local MySQL administrator
password. Keep it private.

### 2. Create and activate a virtual environment

In PowerShell, from the project directory:

```powershell
cd D:\cloud
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

If PowerShell blocks activation, use this only for the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### 3. Create the local database and least-privilege app user

Open MySQL Command Line Client or PowerShell where `mysql.exe` is on `PATH`.
Import the schema as your MySQL administrator:

```powershell
Get-Content -Raw .\database.sql | mysql -u root -p
```

Then connect as `root` and run the following, replacing the example password
with a new local-only password:

```sql
CREATE USER 'student_app'@'localhost' IDENTIFIED BY 'replace-with-a-local-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON student_management.* TO 'student_app'@'localhost';
```

If you already created this user, do not repeat `CREATE USER`; use
`ALTER USER ... IDENTIFIED BY ...` to rotate its password.

If upgrading a database created by an earlier CampusDesk version, run this
once before starting the new code:

```sql
ALTER TABLE admins ADD COLUMN is_superadmin BOOLEAN NOT NULL DEFAULT FALSE;
UPDATE admins SET is_superadmin = TRUE ORDER BY id ASC LIMIT 1;
```

This promotes the first existing administrator to primary admin.

### 4. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set `SECRET_KEY`, `DB_PASSWORD`, and the database values. Create
a random development secret without saving it to source control:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy the printed value into `.env`. Leave `S3_BUCKET` empty for the first local
CRUD test. The supplied `.gitignore` excludes `.env`; never commit it.

### 5. Create the primary administrator and run

```powershell
python -m flask --app app init-admin
python -m flask --app app run --host 127.0.0.1 --port 5000
```

The first-run command creates the default username `admin` and generates a
unique, strong initial password, shown only in the terminal. Save it securely
and sign in at `http://127.0.0.1:5000`. There is deliberately no shared,
hardcoded default password. Only this primary account can open **Admin
accounts** and create additional administrator usernames and passwords;
accounts it creates cannot create more accounts.

### 6. Run automated tests

In another PowerShell window, activate the same environment and run:

```powershell
cd D:\cloud
.\.venv\Scripts\Activate.ps1
python -m pytest -q
```

These focused tests use a small fake database connection and do not require AWS
or a running MySQL server. For the complete manual local test, use a real MySQL
database and follow [`docs/testing-checklist.md`](docs/testing-checklist.md).

### 7. Try S3 uploads locally (optional)

Create a private development bucket as described in the AWS guide. For local
development, prefer an AWS IAM Identity Center profile with the minimum S3
permissions:

```powershell
aws configure sso --profile student-management-dev
aws sso login --profile student-management-dev
```

Set `AWS_PROFILE=student-management-dev`, `AWS_REGION`, and `S3_BUCKET` in
`.env`. The AWS SDK uses the SSO session; do not put access keys in the project.
Restart Flask and upload a test-only image or document.

## AWS deployment

Follow [`docs/aws-deployment-guide.md`](docs/aws-deployment-guide.md) in order.
The deployment uses a private RDS MySQL database as an **optional eighth AWS
service**. RDS is not in the required seven-service list, but it is the simplest
shared MySQL option for a load-balanced, multi-instance app. Running MySQL on
each EC2 instance would create separate databases and lose the single shared
student list.

Review current AWS pricing before creating anything. An Application Load
Balancer, two EC2 instances, EBS volumes, RDS, storage, and data transfer can
incur charges even during a college demo. Set a billing budget/alert first and
delete temporary resources after the presentation.

## How the seven required AWS services are used

| Service | Practical implementation |
|---|---|
| Amazon EC2 | Runs the Flask app with Gunicorn as a systemd service. |
| Amazon S3 | Stores profile images and documents in a private bucket; app creates expiring download links. |
| AWS IAM | EC2 role permits only required S3 object access and retrieval of runtime secrets from Parameter Store. No embedded keys. |
| Amazon EBS | Encrypted `gp3` EC2 boot volumes; guide includes a separate data-volume persistence demonstration. |
| Amazon VPC | Custom VPC, public ALB/app subnets, Internet Gateway, route tables and narrowly scoped security groups; database subnet group remains private. |
| Elastic Load Balancing | Application Load Balancer forwards port 80/443 to the app target group on port 8000 and checks `/health`. |
| EC2 Auto Scaling | Launch Template and Auto Scaling group maintain at least two application instances and replace unhealthy hosts. |

## Security and capstone limitations

- This is a classroom project, not a production student-information system.
  Use fabricated records and test files for demonstrations.
- For real data, require HTTPS, formal institutional approval, access reviews,
  backups, monitoring, retention rules, audit logging, and a privacy/security
  assessment.
- The database columns named `profile_image_url` and `document_url` store S3
  **object keys**, not public URLs. Each view creates a temporary signed URL so
  S3 objects remain private.
- The initial `admin` login is a primary administrator; additional accounts
  are created from its protected Admin accounts page.
- Deleting a student intentionally does not delete their S3 files. Review and
  clean up those objects separately to avoid accidental evidence/data loss.
- Configure a domain and an ACM certificate before using `APP_ENV=production`
  with browser login over HTTPS. Do not use real student data over plain HTTP.

## Troubleshooting

| Symptom | Check |
|---|---|
| `Access denied for user` | Verify MySQL user/password, database name, host and grants; check `.env` was loaded after edits. |
| `Can't connect to MySQL server` | Confirm MySQL is running and `DB_HOST`/port are correct. In AWS, check the RDS status and that its security group permits port 3306 from the app security group. |
| `No module named ...` | Activate `.venv` and run `python -m pip install -r requirements.txt`. |
| `SECRET_KEY must be set` | Set a strong `SECRET_KEY` in the environment or local `.env`; do not commit it. |
| S3 upload fails locally | Check bucket name/region and the active AWS profile's S3 policy; ensure bucket public access stays blocked. |
| S3 upload fails on EC2 | Confirm the instance has the intended IAM role, bucket/region values, and S3 permissions. Do not solve this by adding access keys to `.env`. |
| ALB target unhealthy | Check `/health`, target port 8000, app systemd status/logs, and that the EC2 security group allows port 8000 from the ALB security group. |
| Sign-in cookie not kept | For production, use HTTPS and `APP_ENV=production`; the secure cookie is intentionally not sent over HTTP. |
| `pip install` fails on EC2 | Review `/var/log/cloud-init-output.log`; check the instance has outbound access and enough disk space. |

On Amazon Linux, inspect the service with:

```bash
sudo systemctl status student-management
sudo journalctl -u student-management -n 100 --no-pager
curl -i http://127.0.0.1:8000/health
```

See the staged deployment guide and checklist for AWS Console locations,
networking, scaling, and cleanup.

## Official AWS references

- [Create a VPC for web and database servers](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-example-web-database-servers.html)
- [Amazon Linux 2023 Python](https://docs.aws.amazon.com/linux/al2023/ug/python.html)
- [AWS CLI v2 on Amazon Linux 2023](https://docs.aws.amazon.com/linux/al2023/ug/awscli2.html)
- [IAM roles for EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/iam-roles-for-amazon-ec2.html)
- [Create an Application Load Balancer](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/create-application-load-balancer.html)
- [Create an Auto Scaling group using a launch template](https://docs.aws.amazon.com/autoscaling/ec2/userguide/create-auto-scaling-group.html)
- [Create a MySQL DB instance in Amazon RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_CreateDBInstance.html)
