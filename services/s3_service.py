import boto3


class S3Service:
    """Uses the AWS credential provider chain (an EC2 instance role in AWS)."""

    def __init__(self, configuration):
        self.bucket = configuration.get("S3_BUCKET", "")
        self.region = configuration.get("AWS_REGION", "ap-south-1")
        if not self.bucket:
            raise RuntimeError("S3_BUCKET is not configured.")
        self.client = boto3.client("s3", region_name=self.region)

    def upload_file(self, file_stream, object_key, content_type):
        self.client.upload_fileobj(
            file_stream,
            self.bucket,
            object_key,
            ExtraArgs={"ContentType": content_type},
        )

    def create_download_url(self, object_key, inline=False, expires_in=900):
        disposition = "inline" if inline else "attachment"
        return self.client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": object_key,
                "ResponseContentDisposition": disposition,
            },
            ExpiresIn=expires_in,
        )
