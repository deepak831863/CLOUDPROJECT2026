# Capstone presentation: Student Management System on AWS

## Slide 1 — Title

**CampusDesk: Student Management System using AWS Cloud Services**

Presenter: [name] · B.Tech [branch / semester] · [college]

## Slide 2 — Problem and objective

- Student information is often spread across spreadsheets and folders.
- CampusDesk gives an administrator one place to manage student records,
  search by name or roll number, and securely retrieve files.
- The project demonstrates a small web application and seven practical AWS
  services.

## Slide 3 — Features and technology

- Flask, Bootstrap 5, JavaScript and MySQL.
- Administrator login; create, view, edit, search and delete student records.
- A primary administrator can create additional administrator accounts; those
  accounts cannot create other accounts.
- Profile picture and document uploads to private Amazon S3.
- Password hashes, CSRF-protected forms, parameterized SQL and role-based AWS
  access.

## Slide 4 — Architecture

Show `aws-architecture.svg`. Explain the request path:

1. Browser → public Application Load Balancer.
2. ALB → Flask/Gunicorn instances in an Auto Scaling group.
3. Flask instances → private MySQL database and private S3 objects.
4. EC2 IAM role supplies short-lived AWS permissions; EBS stores each
   instance's boot volume.

## Slide 5 — Database and security

- `students` stores student attributes; `admins` stores password hashes.
- SQL values are parameterized; unique indexes protect roll number and email.
- Student documents are private; the application generates expiring download
  links after administrator authentication.
- No AWS access keys or database passwords are committed to the project.

## Slide 6 — AWS services demonstrated

| Service | Demonstration |
|---|---|
| EC2 | Runs the Flask application as a Gunicorn systemd service. |
| S3 | Stores profile photos/documents with public access blocked. |
| IAM | An EC2 role grants only the required S3 and Parameter Store access. |
| EBS | Encrypted `gp3` boot/data volume; show a marker file surviving stop/start. |
| VPC | Custom network, public subnets, Internet Gateway, routes and restricted security groups. |
| Application Load Balancer | HTTP(S) listener routes traffic to healthy Flask targets. |
| Auto Scaling | Launch Template creates at least two instances and replaces unhealthy instances. |

## Slide 7 — Live demonstration

1. Sign in as the primary administrator and show the protected Admin accounts
   page (optionally create a demo account).
2. Add a fabricated student record.
3. Find the student by name or roll number and edit a field.
4. Upload a test image/PDF and open its expiring S3 download link.
5. Show healthy ALB targets and two Auto Scaling instances.
6. Explain what happens when one test instance is stopped: the ALB routes around
   it and Auto Scaling launches a replacement.

## Slide 8 — Testing, limits and future work

- Automated route tests cover health, authentication and parameterized search.
- Cloud smoke tests cover S3, RDS connectivity, ALB health and instance
  replacement.
- This is a capstone demonstration, not a production student-information
  system. A real institution would add formal privacy review, backups,
  monitoring, stronger authorization, malware scanning and retention rules.
- Future improvements: CSV import/export, audit trail, pagination controls,
  Amazon CloudWatch alarms and a custom HTTPS domain.

## Slide 9 — Conclusion

CampusDesk combines a simple CRUD application with identity-based AWS access,
object storage, a load balancer and replaceable compute. Thank the audience and
invite questions.
