# Test checklist

Use synthetic student records during the demo. Do not upload real student data or
identity documents to a classroom AWS account.

## Local checks

- [ ] `python -m pytest -q` passes.
- [ ] `/health` responds with `{"status":"ok"}`.
- [ ] Anonymous visitors are redirected to the login page for dashboard and
  student pages.
- [ ] `flask --app app init-admin` creates the default `admin` username and
  prints a one-time generated password; sign in with those values.
- [ ] Only the primary administrator can open Admin accounts and create a
  regular administrator; that new account cannot create more accounts.
- [ ] A wrong password does not create an authenticated session.
- [ ] Add a student; confirm required fields and duplicate roll numbers are
  rejected with a helpful message.
- [ ] Search by a partial name and by a roll number.
- [ ] Edit the student's course and semester; confirm the details page changes.
- [ ] Delete a test student after confirming the warning.
- [ ] Check the mobile layout at a narrow browser width.

## AWS checks

- [ ] EC2 instance health checks are passing and `/health` returns HTTP 200.
- [ ] The instance has an IAM role; no AWS access key is present in the source,
  user data, or `.env`.
- [ ] The upload bucket has Block Public Access enabled and server-side
  encryption enabled.
- [ ] Upload a permitted picture and document; verify both objects appear under
  the student prefix in S3.
- [ ] Open each file from the details page. Confirm links are time-limited
  presigned URLs and the objects are not public.
- [ ] Confirm the app instance security group accepts port 8000 only from the
  ALB security group.
- [ ] Confirm the RDS security group accepts port 3306 only from the app
  instance security group.
- [ ] The ALB target group shows healthy targets; terminate one test instance
  and observe Auto Scaling replace it.
- [ ] Add an instance through the Auto Scaling group and verify that the new
  target becomes healthy and can serve the same students and S3 files.
- [ ] Stop and start a single-instance EBS demonstration instance and confirm a
  marker file on its attached data volume remains present.
- [ ] Delete the temporary test records and AWS resources after the
  presentation; keep only resources the project owner intends to pay for.

## Evidence to capture for the presentation

Use screenshots with account IDs, public IP addresses, endpoints, email
addresses and student personal data hidden:

1. Architecture diagram and healthy ALB target group.
2. EC2 instance details showing the attached IAM role and EBS volume.
3. VPC route table showing `0.0.0.0/0` to the Internet Gateway.
4. S3 bucket privacy settings and one example object key.
5. Auto Scaling group showing desired capacity 2 and healthy instances.
6. Student dashboard with fabricated records.
