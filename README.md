# Transcribe Desk

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-S3%20%7C%20Transcribe%20%7C%20Translate-232F3E?logo=amazonaws&logoColor=white)
![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A Flask web app that turns audio and video into text on AWS. Upload a file to S3, transcribe it with Amazon
Transcribe, download the text, and translate it into 30+ languages with Amazon Translate.
Built during my internship.

## Features
- Create S3 bucket (works in any region)
- Upload audio by browsing or dragging a file, with a progress bar
- List all files in a bucket (with a one-click "Transcribe" button)
- Start a transcription job (language picker, format auto-detected)
- Fetch the transcribed text, copy it, or download it as a .txt file
- Translate text between 30+ languages (source language auto-detect supported)
- Clear all resources (with a typed confirmation)

## How it works

```mermaid
flowchart LR
    B[Browser] -->|upload audio| A[Flask app]
    A -->|store file| S3[(Amazon S3)]
    A -->|start job| T[Amazon Transcribe]
    T -->|reads audio| S3
    T -->|transcript| A
    A -->|translate text| TR[Amazon Translate]
    A -->|transcript or translation| B
```

## Screenshots

The app guides you through the workflow one step at a time. Completed steps turn green in the side panel.

### 1. Create a bucket
![Create bucket page](docs/screenshots/01-create-bucket.png)

### 2. Upload audio
Drag and drop or browse for a file, with a live progress bar.

![Upload audio page](docs/screenshots/02-upload-audio.png)

### 3. List bucket files
![Bucket files page](docs/screenshots/03-bucket-files.png)

### 4. Start transcription
![Start transcription page](docs/screenshots/04-start-transcription.png)

### 5. Get the transcript
Copy it, download it as a .txt file, or send it to the translator.

![Get transcript page](docs/screenshots/05-get-transcript.png)

### 6. Translate
![Translate page](docs/screenshots/06-translate.png)

## Project structure
```
.
├── src/
│   ├── app.py                  # Flask routes + AWS logic
│   ├── templates/              # Jinja pages (layout, macros, one file per page)
│   └── static/                 # css/style.css and js/app.js
├── iam/
│   ├── policy-full.json        # IAM policy: all features
│   └── policy-core.json        # IAM policy: everything except "Clean up"
├── docs/screenshots/           # Images used in this README
├── Dockerfile, docker-compose.yml
├── requirements.txt
├── LICENSE
└── README.md
```

## Requirements
- Python 3.9+ (or Docker)
- An AWS account and an IAM user with the permissions listed below
- Amazon S3, Transcribe and Translate must all be available in your region (for example `ap-south-1`, `us-east-1`, `eu-west-1`)

## Quick start (without Docker)
```bash
git clone https://github.com/dinesh-ajmera/aws-transcribe-workflow.git
cd aws-transcribe-workflow
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
aws configure        # access key, secret key, region
python src/app.py
```
Open http://localhost:5000

## Run with Docker
```bash
docker build -t transcribe-desk .

# Pass your AWS credentials as environment variables
docker run --rm -p 5000:5000 \
  -e AWS_ACCESS_KEY_ID=... -e AWS_SECRET_ACCESS_KEY=... -e AWS_DEFAULT_REGION=ap-south-1 \
  transcribe-desk

# Or reuse the credentials from `aws configure`
docker run --rm -p 5000:5000 -v ~/.aws:/home/appuser/.aws:ro transcribe-desk
```
Or with Docker Compose. Copy `.env.example` to `.env`, fill it in, then run:
```bash
docker compose up --build
```
Open http://localhost:5000. On Windows PowerShell put each command on one line and use `$env:USERPROFILE\.aws`
for the volume path. Never bake credentials into the image or commit `.env`.

## AWS permissions

The app uses your own AWS credentials, so that IAM user or role needs the permissions below.
**Fastest way:** attach `iam/policy-full.json` (all features) or `iam/policy-core.json` (no clean-up) to your IAM user.

### Permissions by feature

| Page | AWS service | IAM actions needed |
|---|---|---|
| **Create bucket** | S3 | `s3:CreateBucket` |
| **Upload audio** | S3 | `s3:PutObject`, `s3:AbortMultipartUpload` (large files upload in parts) |
| **Bucket files** | S3 | `s3:ListBucket` |
| **Start transcription** | Transcribe, S3 | `transcribe:StartTranscriptionJob`, `s3:GetObject` (Transcribe reads your audio using your permissions) |
| **Get transcript / Download** | Transcribe | `transcribe:GetTranscriptionJob` |
| **Translate** | Translate | `translate:TranslateText` |
| Translate with **Detect language** | Comprehend | `comprehend:DetectDominantLanguage` |
| **Clean up** (S3) | S3 | `s3:ListAllMyBuckets`, `s3:ListBucket`, `s3:ListBucketVersions`, `s3:DeleteObject`, `s3:DeleteObjectVersion`, `s3:DeleteBucket` |
| **Clean up** (Transcribe) | Transcribe | `transcribe:ListTranscriptionJobs`, `transcribe:DeleteTranscriptionJob` |

If you skip the Clean up page, you can leave out every "Clean up" permission and use `iam/policy-core.json`.

### Policy: all features (`iam/policy-full.json`)
```json
{
  "Version": "2012-10-17",
  "Statement": [
    { "Sid": "S3Buckets", "Effect": "Allow",
      "Action": ["s3:CreateBucket", "s3:ListBucket", "s3:ListBucketVersions", "s3:DeleteBucket"],
      "Resource": "arn:aws:s3:::*" },
    { "Sid": "S3ListAllBuckets", "Effect": "Allow",
      "Action": "s3:ListAllMyBuckets", "Resource": "*" },
    { "Sid": "S3Objects", "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject", "s3:AbortMultipartUpload",
                 "s3:DeleteObject", "s3:DeleteObjectVersion"],
      "Resource": "arn:aws:s3:::*/*" },
    { "Sid": "Transcribe", "Effect": "Allow",
      "Action": ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob",
                 "transcribe:ListTranscriptionJobs", "transcribe:DeleteTranscriptionJob"],
      "Resource": "*" },
    { "Sid": "Translate", "Effect": "Allow",
      "Action": ["translate:TranslateText", "comprehend:DetectDominantLanguage"],
      "Resource": "*" }
  ]
}
```

### Policy: core workflow, no clean-up (`iam/policy-core.json`)
```json
{
  "Version": "2012-10-17",
  "Statement": [
    { "Sid": "S3Buckets", "Effect": "Allow",
      "Action": ["s3:CreateBucket", "s3:ListBucket"], "Resource": "arn:aws:s3:::*" },
    { "Sid": "S3Objects", "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject", "s3:AbortMultipartUpload"],
      "Resource": "arn:aws:s3:::*/*" },
    { "Sid": "Transcribe", "Effect": "Allow",
      "Action": ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob"],
      "Resource": "*" },
    { "Sid": "Translate", "Effect": "Allow",
      "Action": ["translate:TranslateText", "comprehend:DetectDominantLanguage"],
      "Resource": "*" }
  ]
}
```
To limit access to your own buckets, replace `arn:aws:s3:::*` and `arn:aws:s3:::*/*` with
`arn:aws:s3:::your-prefix-*` and `arn:aws:s3:::your-prefix-*/*`. Keep `s3:ListAllMyBuckets` on `"Resource": "*"`.

### Create the IAM user and keys (one time)
1. AWS Console, **IAM**, **Policies**, **Create policy**, **JSON** tab. Paste a policy above and save it as `TranscribeDeskPolicy`.
2. **IAM**, **Users**, **Create user**. On the permissions step choose **Attach policies directly** and select `TranscribeDeskPolicy`.
3. Open the user, **Security credentials**, **Create access key**, choose **Command Line Interface (CLI)**, and copy the Access key ID and Secret access key.
4. On your computer run `aws configure` and enter the key, secret and region (for example `ap-south-1`). Or pass them to Docker as shown below.

Tip: use a practice AWS account or a dedicated IAM user, never your root account, and never commit keys to GitHub.

### If something says "AccessDenied"
| Error appears on | Missing permission |
|---|---|
| Create bucket | `s3:CreateBucket` |
| Upload | `s3:PutObject` (and `s3:AbortMultipartUpload` for big files) |
| Bucket files | `s3:ListBucket` |
| Start transcription, "no permission to access the file" | `s3:GetObject` on that bucket |
| Get transcript | `transcribe:GetTranscriptionJob` |
| Translate with "Detect language" | `comprehend:DetectDominantLanguage` (or pick the source language yourself) |
| Clean up | the Clean up rows in the table above |

## Workflow
1. Create a bucket (unique, lowercase name)
2. Upload your audio file
3. List bucket files to confirm the upload
4. Start transcription and note the job name
5. Fetch the text once the job is completed, then copy, download or translate it
6. Clear all services when done

## Notes
- Amazon Translate accepts up to 10,000 bytes per request, so translate long transcripts in parts.
- Transcribe language codes (e.g. `hi-IN`) differ from Translate codes (e.g. `hi`); the app handles both.
- Uploads are limited to 500 MB per file.
- AWS usage may cost money. Run Clean up when you finish testing.

## Warning
"Clear all services" deletes **all** S3 buckets and Transcribe jobs in the account and region.
Use a practice AWS account.

## License
MIT. See [LICENSE](LICENSE).

## Tech
Python, Flask, boto3 (S3, Transcribe, Translate), HTML/CSS/JavaScript, Docker
