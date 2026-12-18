import boto3
from io import BytesIO

from app.config import AWS_REGION, S3_BUCKET_NAME


# Create an S3 client using the AWS CLI credentials configured on our PC
s3_client = boto3.client(
    "s3",
    region_name=AWS_REGION
)


def upload_to_s3(file_obj, s3_key: str):

    file_obj.seek(0)   # Ensure the complete file is uploaded from the beginning

    s3_client.upload_fileobj(
        Fileobj=file_obj,
        Bucket=S3_BUCKET_NAME,
        Key=s3_key,
        ExtraArgs={
            "ContentType": "application/pdf"
        }
    )



#The PDF is downloaded from S3 into memory as a BytesIO object. Later, pypdf will read this object directly.
def download_from_s3(s3_key: str) -> BytesIO:

    pdf_file = BytesIO()

    s3_client.download_fileobj(
        Bucket=S3_BUCKET_NAME,
        Key=s3_key,
        Fileobj=pdf_file
    )
    
    pdf_file.seek(0)        # Move the cursor to the beginning
    return pdf_file


# Delete an S3 object using its unique storage key
def delete_from_s3(s3_key: str):   
    s3_client.delete_object(
        Bucket=S3_BUCKET_NAME,
        Key=s3_key
    )