"""
Transcribe Desk - an AWS speech-to-text workbench.

Create an S3 bucket -> upload audio -> list bucket files -> start a Transcribe job
-> fetch / download the transcript -> translate it -> clean up.

Run:  python app.py      then open http://localhost:5000
UI lives in templates/ (Jinja) and static/ (CSS + JS).
"""
import os
import re
import time

import boto3
import requests
from boto3.exceptions import S3UploadFailedError
from botocore.exceptions import BotoCoreError, ClientError
from flask import Flask, Response, jsonify, render_template, request, url_for
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # max upload size: 500 MB

# ---------------------------------------------------------------- AWS clients
s3 = boto3.client("s3")
s3_resource = boto3.resource("s3")
transcribe = boto3.client("transcribe")
ec2 = boto3.client("ec2")
translate = boto3.client("translate")

SUPPORTED_FORMATS = {"mp3", "mp4", "wav", "flac", "ogg", "amr", "webm", "m4a"}
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
MAX_TRANSLATE_BYTES = 10000  # Amazon Translate per-request limit

# Transcribe language codes (e.g. hi-IN) differ from Translate codes (e.g. hi)
LANGUAGES = [
    ("en-US", "English (US)"), ("en-GB", "English (UK)"), ("en-IN", "English (India)"),
    ("hi-IN", "Hindi"), ("es-US", "Spanish"), ("fr-FR", "French"), ("de-DE", "German"),
]
TRANSLATE_LANGUAGES = [
    ("en", "English"), ("hi", "Hindi"), ("bn", "Bengali"), ("ta", "Tamil"), ("te", "Telugu"),
    ("mr", "Marathi"), ("gu", "Gujarati"), ("kn", "Kannada"), ("ml", "Malayalam"), ("pa", "Punjabi"),
    ("ur", "Urdu"), ("ar", "Arabic"), ("zh", "Chinese (Simplified)"), ("zh-TW", "Chinese (Traditional)"),
    ("ja", "Japanese"), ("ko", "Korean"), ("es", "Spanish"), ("fr", "French"), ("de", "German"),
    ("it", "Italian"), ("pt", "Portuguese"), ("ru", "Russian"), ("tr", "Turkish"), ("nl", "Dutch"),
    ("pl", "Polish"), ("sv", "Swedish"), ("id", "Indonesian"), ("th", "Thai"), ("vi", "Vietnamese"),
    ("fa", "Persian"), ("he", "Hebrew"), ("uk", "Ukrainian"),
]
LANG_NAMES = dict(TRANSLATE_LANGUAGES)

# Sidebar / home navigation. "danger" items are shown apart from the numbered steps.
STEPS = [
    {"endpoint": "create_bucket", "label": "Create bucket",
     "desc": "Make an S3 bucket to hold your audio files."},
    {"endpoint": "upload", "label": "Upload audio",
     "desc": "Send a file from your computer to the bucket."},
    {"endpoint": "list_objects", "label": "Bucket files",
     "desc": "See what is stored in a bucket and pick a file to transcribe."},
    {"endpoint": "start_transcription", "label": "Start transcription",
     "desc": "Turn a stored audio file into text with Amazon Transcribe."},
    {"endpoint": "fetch_transcription", "label": "Get transcript",
     "desc": "Check a job, then read, copy or download the text."},
    {"endpoint": "translate_text", "label": "Translate",
     "desc": "Translate text into another language."},
    {"endpoint": "clear_all", "label": "Clean up", "danger": True,
     "desc": "Delete every EC2 instance, bucket and job in this account."},
]
DONE_ENDPOINTS = {s["endpoint"] for s in STEPS if not s.get("danger")}


# --------------------------------------------------------------------- Helpers
@app.context_processor
def inject_globals():
    current = next((s for s in STEPS if s["endpoint"] == request.endpoint), None)
    return {"steps": STEPS, "current": current, "region": s3.meta.region_name or "us-east-1"}


def show(template, status=None, kind="ok", **extra):
    """Render a page. kind is 'ok', 'error' or 'info'. Successful actions mark their
    step as done in the browser's progress track."""
    remember = dict(extra.pop("remember", {}))
    if status and kind == "ok" and request.endpoint in DONE_ENDPOINTS:
        remember["done"] = request.endpoint
    return render_template(template, status=status, kind=kind, remember=remember, **extra)


def explain(action, error):
    """Turn a boto3 error into one readable sentence."""
    if isinstance(error, ClientError):
        msg = error.response.get("Error", {}).get("Message") or str(error)
    else:
        msg = str(error)
    return f"{action}: {msg}"


def wants_json():
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# ---------------------------------------------------------------------- Routes
@app.route("/")
def index():
    return render_template("home.html", status=None, remember={})


@app.route("/create-bucket", methods=["GET", "POST"])
def create_bucket():
    if request.method == "POST":
        name = request.form.get("bucket_name", "").strip()
        if not BUCKET_RE.match(name):
            return show("create_bucket.html", "Bucket names need 3-63 characters: lowercase letters, "
                        "numbers, dots and hyphens, starting and ending with a letter or number.", "error")
        region = s3.meta.region_name
        try:
            # Regions other than us-east-1 need an explicit LocationConstraint
            if region in (None, "us-east-1"):
                s3.create_bucket(Bucket=name)
            else:
                s3.create_bucket(Bucket=name,
                                 CreateBucketConfiguration={"LocationConstraint": region})
        except (ClientError, BotoCoreError) as e:
            return show("create_bucket.html", explain("Could not create the bucket", e), "error")
        return show("create_bucket.html", f"Bucket '{name}' created.",
                    remember={"bucket": name},
                    next_url=url_for("upload"), next_label="Upload audio")
    return show("create_bucket.html")


@app.route("/upload", methods=["GET", "POST"])
def upload():
    if request.method == "POST":
        bucket = request.form.get("bucket_name", "").strip()
        file = request.files.get("file")
        ok, message, remember = False, "", {}
        if not bucket:
            message = "Enter the bucket name."
        elif not file or not file.filename:
            message = "Choose an audio file to upload."
        else:
            file_name = secure_filename(file.filename)
            try:
                s3.upload_fileobj(file.stream, bucket, file_name)  # streams straight to S3
                ok, message = True, f"Uploaded {file_name} to {bucket}."
                remember = {"bucket": bucket, "key": file_name, "done": "upload"}
            except (ClientError, S3UploadFailedError, BotoCoreError) as e:
                message = explain("Upload failed", e)

        next_url = url_for("start_transcription", bucket_name=bucket, audio_file_name=remember.get("key", ""))
        if wants_json():
            return jsonify(ok=ok, message=message, remember=remember,
                           next_url=next_url if ok else None, next_label="Start transcription"), (200 if ok else 400)
        remember.pop("done", None)  # show() adds it for full-page renders
        return show("upload.html", message, "ok" if ok else "error", remember=remember,
                    next_url=next_url if ok else None, next_label="Start transcription")
    return show("upload.html")


@app.route("/list-objects")
def list_objects():
    bucket = request.args.get("bucket_name", "").strip()
    if not bucket:
        return show("list_objects.html")
    try:
        objects, total = [], 0
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            for o in page.get("Contents", []):
                total += o["Size"]
                ext = o["Key"].rsplit(".", 1)[-1].lower() if "." in o["Key"] else ""
                objects.append({"key": o["Key"], "size": human_size(o["Size"]),
                                "modified": o["LastModified"].strftime("%Y-%m-%d %H:%M"),
                                "can_transcribe": ext in SUPPORTED_FORMATS})
    except (ClientError, BotoCoreError) as e:
        return show("list_objects.html", explain("Could not list the bucket", e), "error")
    if not objects:
        return show("list_objects.html", f"'{bucket}' is empty. Upload audio to get started.", "info",
                    objects=[], bucket=bucket, remember={"bucket": bucket},
                    next_url=url_for("upload"), next_label="Upload audio")
    return show("list_objects.html", f"{len(objects)} file(s) in '{bucket}', {human_size(total)} in total.",
                objects=objects, bucket=bucket, remember={"bucket": bucket})


@app.route("/start-transcription", methods=["GET", "POST"])
def start_transcription():
    if request.method == "POST":
        bucket = request.form.get("bucket_name", "").strip()
        key = request.form.get("audio_file_name", "").strip()
        language = request.form.get("language", "en-US")
        if not bucket or not key:
            return show("start_transcription.html", "Enter both the bucket name and the file name.",
                        "error", languages=LANGUAGES, language=language)
        job_name = "transcribe-job-" + str(int(time.time()))
        params = {
            "TranscriptionJobName": job_name,
            "Media": {"MediaFileUri": f"s3://{bucket}/{key}"},
            "LanguageCode": language,
        }
        ext = os.path.splitext(key)[1].lstrip(".").lower()
        if ext in SUPPORTED_FORMATS:  # otherwise Transcribe auto-detects the format
            params["MediaFormat"] = ext
        try:
            transcribe.start_transcription_job(**params)
        except (ClientError, BotoCoreError) as e:
            return show("start_transcription.html", explain("Could not start the job", e), "error",
                        languages=LANGUAGES, language=language)
        return show("start_transcription.html", f"Job {job_name} started. It usually takes under a minute.",
                    languages=LANGUAGES, language=language, job_name=job_name,
                    remember={"bucket": bucket, "key": key, "job": job_name},
                    next_url=url_for("fetch_transcription", job_name=job_name, auto=1),
                    next_label="Get transcript")
    return show("start_transcription.html", languages=LANGUAGES, language="en-US")


class TranscriptError(Exception):
    """Raised when a job or its transcript cannot be read."""


def load_transcript(job_name):
    """Return (status, text, failure_reason). `text` is set only when COMPLETED."""
    try:
        job = transcribe.get_transcription_job(TranscriptionJobName=job_name)["TranscriptionJob"]
    except (ClientError, BotoCoreError) as e:
        raise TranscriptError(explain("Could not find the job", e))

    status = job["TranscriptionJobStatus"]
    if status == "COMPLETED":
        try:
            r = requests.get(job["Transcript"]["TranscriptFileUri"], timeout=30)
            r.raise_for_status()
            return status, r.json()["results"]["transcripts"][0]["transcript"], None
        except (requests.RequestException, KeyError, IndexError, ValueError) as e:
            raise TranscriptError(f"The job finished but the transcript could not be downloaded: {e}")
    return status, None, job.get("FailureReason")


@app.route("/fetch-transcription", methods=["GET", "POST"])
def fetch_transcription():
    if request.method == "GET":
        job_name = request.args.get("job_name", "").strip()
        # /fetch-transcription?job_name=...&auto=1 checks straight away (used after starting a job)
        if job_name and request.args.get("auto"):
            return check_job(job_name)
        return show("fetch_transcription.html", job_name=job_name)
    return check_job(request.form.get("job_name", "").strip())


def check_job(job_name):
    if not job_name:
        return show("fetch_transcription.html", "Enter a job name.", "error")
    try:
        status, text, reason = load_transcript(job_name)
    except TranscriptError as e:
        return show("fetch_transcription.html", str(e), "error", job_name=job_name)

    if status == "COMPLETED":
        words = len(text.split())
        return show("fetch_transcription.html", f"Transcription completed. {words} word(s).",
                    job_name=job_name, output=text, remember={"job": job_name})
    if status == "FAILED":
        return show("fetch_transcription.html", f"Transcription failed: {reason}. "
                    "Check the file format, language and that the file is in the bucket.", "error",
                    job_name=job_name)
    return show("fetch_transcription.html", f"Job is {status.replace('_', ' ').lower()}.", "info",
                job_name=job_name, pending=True)


@app.route("/download-transcription/<job_name>")
def download_transcription(job_name):
    """Send the finished transcript as a .txt file download."""
    try:
        status, text, _ = load_transcript(job_name)
    except TranscriptError as e:
        return show("fetch_transcription.html", str(e), "error", job_name=job_name), 404
    if status != "COMPLETED":
        return show("fetch_transcription.html", f"Job is {status.lower()}; there is no text to download yet.",
                    "info", job_name=job_name, pending=status != "FAILED"), 409
    filename = secure_filename(job_name) or "transcription"
    return Response(text, mimetype="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.txt"'})


@app.route("/translate", methods=["GET", "POST"])
def translate_text():
    langs = dict(languages=TRANSLATE_LANGUAGES)
    if request.method == "GET":
        return show("translate.html", text="", source="auto", target="hi", **langs)

    text = request.form.get("text", "").strip()
    source = request.form.get("source", "auto")
    target = request.form.get("target", "hi")
    form = dict(text=text, source=source, target=target, **langs)

    if request.form.get("prefill"):  # arrived from the transcript page: just fill the box
        return show("translate.html", **form)
    if not text:
        return show("translate.html", "Enter some text to translate.", "error", **form)
    if len(text.encode("utf-8")) > MAX_TRANSLATE_BYTES:
        return show("translate.html", f"The text is over the {MAX_TRANSLATE_BYTES:,}-byte limit. "
                    "Translate it in smaller parts.", "error", **form)
    if source == target:
        return show("translate.html", "Choose two different languages.", "error", **form)
    try:
        resp = translate.translate_text(Text=text, SourceLanguageCode=source, TargetLanguageCode=target)
    except (ClientError, BotoCoreError) as e:
        return show("translate.html", explain("Translation failed", e), "error", **form)
    src = resp["SourceLanguageCode"]
    return show("translate.html",
                f"Translated from {LANG_NAMES.get(src, src)} to {LANG_NAMES.get(target, target)}.",
                output=resp["TranslatedText"], **form)


# ------------------------------------------------------------ Clear everything
def delete_all_ec2_instances():
    ids = [i["InstanceId"] for r in ec2.describe_instances()["Reservations"]
           for i in r["Instances"] if i["State"]["Name"] not in ("terminated", "shutting-down")]
    if ids:
        ec2.terminate_instances(InstanceIds=ids)
    return f"EC2 instances terminated: {len(ids)}"


def delete_all_s3_buckets():
    deleted = []
    for bucket in s3.list_buckets()["Buckets"]:
        b = s3_resource.Bucket(bucket["Name"])
        b.object_versions.delete()  # every object/version, however many
        b.delete()
        deleted.append(bucket["Name"])
    return f"S3 buckets deleted: {len(deleted)}"


def delete_all_transcription_jobs():
    count, kwargs = 0, {}
    while True:
        page = transcribe.list_transcription_jobs(**kwargs)
        for job in page["TranscriptionJobSummaries"]:
            transcribe.delete_transcription_job(TranscriptionJobName=job["TranscriptionJobName"])
            count += 1
        if "NextToken" not in page:
            return f"Transcription jobs deleted: {count}"
        kwargs["NextToken"] = page["NextToken"]


@app.route("/clear-all", methods=["GET", "POST"])
def clear_all():
    if request.method == "POST":
        if request.form.get("confirm", "").strip() != "DELETE":
            return show("clear_all.html", "Type DELETE exactly to confirm. Nothing was deleted.", "error")
        try:
            report = [delete_all_ec2_instances(), delete_all_s3_buckets(), delete_all_transcription_jobs()]
        except (ClientError, BotoCoreError) as e:
            return show("clear_all.html", explain("Cleanup stopped", e), "error")
        return show("clear_all.html", "All resources cleared.", report=report,
                    remember={"reset": True})
    return show("clear_all.html")


@app.errorhandler(413)
def too_large(_):
    message = "That file is over the 500 MB limit. Compress it or split it into parts."
    if wants_json():
        return jsonify(ok=False, message=message), 413
    return show("upload.html", message, "error"), 413


if __name__ == "__main__":
    # Local use: python app.py. HOST/PORT/FLASK_DEBUG can be overridden with environment variables.
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5000")),
            debug=os.getenv("FLASK_DEBUG") == "1")
