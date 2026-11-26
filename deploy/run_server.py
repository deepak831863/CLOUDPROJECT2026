"""Fetch runtime secrets from Parameter Store, then start Gunicorn."""

import os
import sys

import boto3


def main():
    region = os.environ["AWS_REGION"]
    ssm = boto3.client("ssm", region_name=region)
    for environment_name, parameter_name in (
        ("SECRET_KEY", os.environ["SECRET_KEY_PARAMETER"]),
        ("DB_PASSWORD", os.environ["DB_PASSWORD_PARAMETER"]),
    ):
        response = ssm.get_parameter(Name=parameter_name, WithDecryption=True)
        os.environ[environment_name] = response["Parameter"]["Value"]

    if len(sys.argv) > 1:
        arguments = [
            sys.executable,
            "-m",
            "flask",
            "--app",
            "app",
            *sys.argv[1:],
        ]
    else:
        arguments = [
            sys.executable,
            "-m",
            "gunicorn",
            "--bind",
            "0.0.0.0:8000",
            "--workers",
            "2",
            "--timeout",
            "60",
            "app:app",
        ]
    os.execv(sys.executable, arguments)


if __name__ == "__main__":
    main()
