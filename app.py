import logging
import mimetypes
import os
import re
import secrets
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps
from pathlib import Path

import click
import pymysql
from dotenv import load_dotenv
from botocore.exceptions import BotoCoreError
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_wtf.csrf import CSRFProtect
from pymysql.cursors import DictCursor
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

load_dotenv()

from config import Config
from services.s3_service import S3Service

csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message_category = "warning"

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
ALLOWED_DOCUMENT_EXTENSIONS = {"pdf", "doc", "docx", "txt"}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass
class AdminUser(UserMixin):
    id: int
    username: str
    is_superadmin: bool = False


def superadmin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_superadmin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if app.config["APP_ENV"] == "production" and not os.getenv("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY must be set when APP_ENV=production.")
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = os.urandom(32)

    logging.basicConfig(level=logging.INFO)
    csrf.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            admin_id = int(user_id)
        except (TypeError, ValueError):
            return None
        with get_db(app) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id, username, is_superadmin FROM admins WHERE id = %s",
                    (admin_id,),
                )
                row = cursor.fetchone()
        return (
            AdminUser(
                id=row["id"],
                username=row["username"],
                is_superadmin=bool(row["is_superadmin"]),
            )
            if row
            else None
        )

    def database_connection():
        return get_db(app)

    def get_student(student_id):
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM students WHERE id = %s",
                    (student_id,),
                )
                student = cursor.fetchone()
        if student is None:
            abort(404)
        return student

    def signed_file_url(object_key, inline=False):
        if not object_key:
            return None
        try:
            return S3Service(app.config).create_download_url(
                object_key, inline=inline
            )
        except (BotoCoreError, RuntimeError):
            app.logger.exception("Could not create an S3 download link.")
            flash(
                "A stored file could not be opened. Check the S3 bucket and "
                "the EC2 instance role configuration.",
                "danger",
            )
            return None

    @app.context_processor
    def inject_navigation_state():
        return {"active_endpoint": request.endpoint}

    @app.get("/health")
    def health():
        return jsonify(status="ok"), 200

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            with database_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT id, username, password_hash, is_superadmin "
                        "FROM admins WHERE username = %s",
                        (username,),
                    )
                    admin = cursor.fetchone()
            if admin and check_password_hash(admin["password_hash"], password):
                login_user(
                    AdminUser(
                        id=admin["id"],
                        username=admin["username"],
                        is_superadmin=bool(admin["is_superadmin"]),
                    )
                )
                session.permanent = True
                flash("Welcome back.", "success")
                return redirect(url_for("dashboard"))
            flash("The username or password was not correct.", "danger")
        return render_template("login.html")

    @app.post("/logout")
    @login_required
    def logout():
        logout_user()
        flash("You have been signed out.", "info")
        return redirect(url_for("login"))

    @app.route("/admin-accounts", methods=["GET", "POST"])
    @superadmin_required
    def admin_accounts():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            errors = []
            if not username or len(username) > 80:
                errors.append("Username must contain 1 to 80 characters.")
            if len(password) < 12:
                errors.append("Password must contain at least 12 characters.")
            elif len(password) > 256:
                errors.append("Password must be no more than 256 characters.")
            if password != confirm_password:
                errors.append("The passwords do not match.")
            for error in errors:
                flash(error, "danger")
            if not errors:
                try:
                    with database_connection() as connection:
                        with connection.cursor() as cursor:
                            cursor.execute(
                                "INSERT INTO admins "
                                "(username, password_hash, is_superadmin) "
                                "VALUES (%s, %s, %s)",
                                (username, generate_password_hash(password), False),
                            )
                        connection.commit()
                except pymysql.err.IntegrityError as error:
                    if error.args and error.args[0] == 1062:
                        flash("That username is already in use.", "danger")
                    else:
                        raise
                else:
                    flash(f"Administrator account '{username}' created.", "success")
                    return redirect(url_for("admin_accounts"))

        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id, username, is_superadmin, created_at "
                    "FROM admins ORDER BY id"
                )
                admin_rows = cursor.fetchall()
        return render_template("admin_accounts.html", admins=admin_rows)

    @app.get("/")
    @login_required
    def dashboard():
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS total FROM students")
                total_students = cursor.fetchone()["total"]
                cursor.execute("SELECT COUNT(DISTINCT course) AS total FROM students")
                total_courses = cursor.fetchone()["total"]
                cursor.execute(
                    "SELECT COUNT(*) AS total FROM students "
                    "WHERE created_at >= DATE_SUB(CURRENT_TIMESTAMP, INTERVAL 7 DAY)"
                )
                new_students_week = cursor.fetchone()["total"]
                cursor.execute(
                    "SELECT id, roll_number, full_name, course, semester, "
                    "profile_image_url, created_at FROM students "
                    "ORDER BY created_at DESC, id DESC LIMIT 5"
                )
                recent_students = cursor.fetchall()
                cursor.execute(
                    "SELECT course, COUNT(*) AS total FROM students "
                    "GROUP BY course ORDER BY total DESC, course ASC LIMIT 5"
                )
                course_stats = cursor.fetchall()
        return render_template(
            "dashboard.html",
            total_students=total_students,
            total_courses=total_courses,
            new_students_week=new_students_week,
            recent_students=recent_students,
            course_stats=course_stats,
            signed_file_url=signed_file_url,
        )

    @app.get("/students")
    @login_required
    def students():
        search = request.args.get("q", "").strip()
        try:
            page = max(1, int(request.args.get("page", "1")))
        except ValueError:
            page = 1
        per_page = 20
        offset = (page - 1) * per_page
        where_clause = ""
        parameters = []
        if search:
            where_clause = "WHERE full_name LIKE %s OR roll_number LIKE %s"
            pattern = f"%{search}%"
            parameters.extend([pattern, pattern])
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT COUNT(*) AS total FROM students {where_clause}",
                    tuple(parameters),
                )
                total = cursor.fetchone()["total"]
                cursor.execute(
                    "SELECT id, roll_number, full_name, email, phone, course, "
                    "semester, profile_image_url, created_at FROM students "
                    f"{where_clause} ORDER BY created_at DESC, id DESC "
                    "LIMIT %s OFFSET %s",
                    tuple(parameters + [per_page, offset]),
                )
                student_rows = cursor.fetchall()
        return render_template(
            "students.html",
            students=student_rows,
            search=search,
            page=page,
            per_page=per_page,
            total=total,
            signed_file_url=signed_file_url,
        )

    @app.route("/students/add", methods=["GET", "POST"])
    @login_required
    def add_student():
        if request.method == "POST":
            data, errors = student_form_data()
            if errors:
                for error in errors:
                    flash(error, "danger")
                return render_template("add_student.html", student=data), 400
            try:
                with database_connection() as connection:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "INSERT INTO students "
                            "(roll_number, full_name, email, phone, course, semester) "
                            "VALUES (%s, %s, %s, %s, %s, %s)",
                            (
                                data["roll_number"],
                                data["full_name"],
                                data["email"],
                                data["phone"],
                                data["course"],
                                data["semester"],
                            ),
                        )
                        student_id = cursor.lastrowid
                    connection.commit()
            except pymysql.err.IntegrityError as error:
                if error.args and error.args[0] == 1062:
                    flash("That roll number or email address is already registered.", "danger")
                    return render_template("add_student.html", student=data), 409
                raise
            flash("Student added successfully.", "success")
            return redirect(url_for("student_details", student_id=student_id))
        return render_template("add_student.html", student={})

    @app.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_student(student_id):
        student = get_student(student_id)
        if request.method == "POST":
            data, errors = student_form_data()
            if errors:
                for error in errors:
                    flash(error, "danger")
                return render_template(
                    "edit_student.html", student={**student, **data}
                ), 400
            try:
                with database_connection() as connection:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "UPDATE students SET roll_number = %s, full_name = %s, "
                            "email = %s, phone = %s, course = %s, semester = %s "
                            "WHERE id = %s",
                            (
                                data["roll_number"],
                                data["full_name"],
                                data["email"],
                                data["phone"],
                                data["course"],
                                data["semester"],
                                student_id,
                            ),
                        )
                    connection.commit()
            except pymysql.err.IntegrityError as error:
                if error.args and error.args[0] == 1062:
                    flash("That roll number or email address belongs to another student.", "danger")
                    return render_template(
                        "edit_student.html", student={**student, **data}
                    ), 409
                raise
            flash("Student details updated.", "success")
            return redirect(url_for("student_details", student_id=student_id))
        return render_template("edit_student.html", student=student)

    @app.post("/students/<int:student_id>/delete")
    @login_required
    def delete_student(student_id):
        get_student(student_id)
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM students WHERE id = %s", (student_id,))
            connection.commit()
        flash("Student record deleted. Any S3 files are left untouched.", "info")
        return redirect(url_for("students"))

    @app.get("/students/<int:student_id>")
    @login_required
    def student_details(student_id):
        student = get_student(student_id)
        return render_template(
            "student_details.html",
            student=student,
            profile_url=signed_file_url(student["profile_image_url"], inline=True),
            document_url=signed_file_url(student["document_url"]),
        )

    @app.route("/students/<int:student_id>/uploads", methods=["GET", "POST"])
    @login_required
    def upload_documents(student_id):
        student = get_student(student_id)
        if request.method == "POST":
            file_kind = request.form.get("file_kind", "")
            upload = request.files.get("file")
            if file_kind not in {"profile_image", "document"}:
                flash("Choose whether this is a profile image or a document.", "danger")
                return render_template("upload_documents.html", student=student), 400
            if upload is None or not upload.filename:
                flash("Choose a file before uploading.", "danger")
                return render_template("upload_documents.html", student=student), 400
            filename = secure_filename(upload.filename)
            extension = Path(filename).suffix.lower().lstrip(".")
            allowed = (
                ALLOWED_IMAGE_EXTENSIONS
                if file_kind == "profile_image"
                else ALLOWED_DOCUMENT_EXTENSIONS
            )
            if not filename or extension not in allowed:
                flash(
                    "Unsupported file type. Images: JPG, PNG, WEBP. "
                    "Documents: PDF, DOC, DOCX, TXT.",
                    "danger",
                )
                return render_template("upload_documents.html", student=student), 400
            upload.stream.seek(0, os.SEEK_END)
            file_size = upload.stream.tell()
            upload.stream.seek(0)
            if file_size > app.config["MAX_UPLOAD_BYTES"]:
                flash("The upload must be no larger than 5 MB.", "danger")
                return render_template("upload_documents.html", student=student), 413
            object_key = (
                f"students/{student_id}/{file_kind}/"
                f"{uuid.uuid4().hex}-{filename}"
            )
            content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            try:
                S3Service(app.config).upload_file(
                    upload.stream, object_key, content_type
                )
            except (BotoCoreError, RuntimeError, OSError):
                app.logger.exception("Student file upload failed.")
                flash(
                    "The file could not be uploaded. Check S3_BUCKET, AWS_REGION, "
                    "network access, and the EC2 role permissions.",
                    "danger",
                )
                return render_template("upload_documents.html", student=student), 502
            column_name = (
                "profile_image_url"
                if file_kind == "profile_image"
                else "document_url"
            )
            with database_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"UPDATE students SET {column_name} = %s WHERE id = %s",
                        (object_key, student_id),
                    )
                connection.commit()
            flash("File uploaded securely to the configured S3 bucket.", "success")
            return redirect(url_for("student_details", student_id=student_id))
        return render_template("upload_documents.html", student=student)

    @app.errorhandler(pymysql.MySQLError)
    def handle_database_error(error):
        app.logger.exception("Database operation failed: %s", error)
        return (
            render_template(
                "error.html",
                title="Database unavailable",
                message=(
                    "The application could not reach MySQL. Check the database "
                    "host, credentials, security group, and whether the schema "
                    "has been imported."
                ),
            ),
            503,
        )

    @app.errorhandler(413)
    def handle_large_request(_error):
        return (
            render_template(
                "error.html",
                title="Upload too large",
                message="Choose a file no larger than 5 MB.",
            ),
            413,
        )

    @app.cli.command("init-admin")
    @click.option("--username", default="admin", show_default=True)
    def init_admin(username):
        """Create the first administrator and print a one-time generated password."""
        username = username.strip()
        if not username or len(username) > 80:
            raise click.ClickException("Username must contain 1 to 80 characters.")
        password = secrets.token_urlsafe(24)
        with database_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS total FROM admins")
                if cursor.fetchone()["total"]:
                    raise click.ClickException(
                        "An administrator already exists. Only the primary "
                        "administrator can create accounts from /admin-accounts."
                    )
                cursor.execute(
                    "INSERT INTO admins "
                    "(username, password_hash, is_superadmin) VALUES (%s, %s, %s)",
                    (username, generate_password_hash(password), True),
                )
            connection.commit()
        click.echo("Primary administrator created.")
        click.echo(f"Username: {username}")
        click.echo(f"Generated password (shown once): {password}")
        click.echo("Save this password now; it will not be shown again.")

    return app


@contextmanager
def get_db(app):
    configuration = app.config
    ssl_ca = configuration.get("DB_SSL_CA")
    options = {
        "host": configuration["DB_HOST"],
        "port": int(configuration["DB_PORT"]),
        "user": configuration["DB_USER"],
        "password": configuration["DB_PASSWORD"],
        "database": configuration["DB_NAME"],
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "connect_timeout": 5,
    }
    if ssl_ca:
        options["ssl"] = {"ca": ssl_ca}
    connection = pymysql.connect(**options)
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def student_form_data():
    data = {
        "roll_number": request.form.get("roll_number", "").strip(),
        "full_name": request.form.get("full_name", "").strip(),
        "email": request.form.get("email", "").strip().lower(),
        "phone": request.form.get("phone", "").strip(),
        "course": request.form.get("course", "").strip(),
        "semester": request.form.get("semester", "").strip(),
    }
    errors = []
    required_limits = {
        "roll_number": 40,
        "full_name": 120,
        "email": 254,
        "phone": 30,
        "course": 100,
    }
    labels = {
        "roll_number": "Roll number",
        "full_name": "Full name",
        "email": "Email",
        "phone": "Phone",
        "course": "Course",
    }
    for field, limit in required_limits.items():
        if not data[field]:
            errors.append(f"{labels[field]} is required.")
        elif len(data[field]) > limit:
            errors.append(f"{labels[field]} must be at most {limit} characters.")
    if data["email"] and not EMAIL_PATTERN.match(data["email"]):
        errors.append("Enter a valid email address.")
    if data["phone"] and len(data["phone"]) > 30:
        errors.append("Phone must be at most 30 characters.")
    try:
        semester = int(data["semester"])
        if not 1 <= semester <= 12:
            raise ValueError
        data["semester"] = semester
    except ValueError:
        errors.append("Semester must be a number from 1 to 12.")
    return data, errors


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=app.config["APP_ENV"] == "development")
