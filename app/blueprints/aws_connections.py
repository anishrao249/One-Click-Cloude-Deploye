"""AWS connection management: IAM credentials (encrypted), region, key pair, PEM path, verification."""
import time

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db, limiter
from ..forms import AwsConnectionForm
from ..models import AwsConnection, Environment, utcnow
from ..security import api_error, owned_or_404
from ..services import activity, aws, pemkeys
from ..services.crypto import decrypt, encrypt

bp = Blueprint("aws_connections", __name__)

_META_CACHE: dict[tuple, tuple[float, dict]] = {}


def credentials(conn: AwsConnection) -> aws.Credentials:
    return aws.Credentials(decrypt(conn.access_key_id_enc), decrypt(conn.secret_access_key_enc))


def visible_connections():
    q = AwsConnection.query
    if not current_user.is_admin:
        q = q.filter(AwsConnection.user_id == current_user.id)
    return q.order_by(AwsConnection.id).all()


@bp.get("/aws/connections")
@login_required
def index():
    return render_template("aws/list.html", connections=visible_connections())


def _save(form: AwsConnectionForm, conn: AwsConnection | None):
    creating = conn is None
    if creating and (not form.access_key_id.data or not form.secret_access_key.data):
        form.access_key_id.errors.append("Access key ID and secret access key are required.")
        return None
    try:
        pemkeys.load_private_key(form.pem_path.data.strip())
    except pemkeys.PemError as exc:
        form.pem_path.errors.append(str(exc))
        return None
    if creating:
        conn = AwsConnection(user_id=current_user.id)
        db.session.add(conn)
    conn.name = form.name.data.strip()
    conn.default_region = form.default_region.data.strip()
    conn.key_pair_name = form.key_pair_name.data.strip()
    conn.pem_path = form.pem_path.data.strip()
    if form.access_key_id.data:
        conn.access_key_id_enc = encrypt(form.access_key_id.data.strip())
        conn.access_key_last4 = form.access_key_id.data.strip()[-4:]
    if form.secret_access_key.data:
        conn.secret_access_key_enc = encrypt(form.secret_access_key.data.strip())
    conn.status = "unverified"
    db.session.commit()
    activity.record(current_user.id, "aws_connection", f"{'Created' if creating else 'Updated'} AWS connection "
                                                       f"'{conn.name}'")
    return conn


@bp.route("/aws/connections/new", methods=["GET", "POST"])
@login_required
def new():
    form = AwsConnectionForm()
    if request.method == "GET":
        cfg = current_app.config
        form.pem_path.data = cfg.get("DEFAULT_PEM_PATH") or form.pem_path.data
        form.key_pair_name.data = cfg.get("DEFAULT_KEY_PAIR_NAME") or form.key_pair_name.data
        form.default_region.data = cfg.get("DEFAULT_AWS_REGION") or form.default_region.data
    if form.validate_on_submit():
        conn = _save(form, None)
        if conn:
            flash("AWS connection saved. Verify it to check credentials, key pair and permissions.", "success")
            return redirect(url_for("aws_connections.detail", conn_id=conn.id))
    return render_template("aws/form.html", form=form, conn=None)


@bp.route("/aws/connections/<int:conn_id>/edit", methods=["GET", "POST"])
@login_required
def edit(conn_id):
    conn = owned_or_404(AwsConnection, conn_id, "user_id")
    form = AwsConnectionForm(obj=conn)
    if request.method == "GET":
        form.access_key_id.data = ""
    if form.validate_on_submit():
        if _save(form, conn):
            flash("AWS connection updated. Verify it again.", "success")
            return redirect(url_for("aws_connections.detail", conn_id=conn.id))
    return render_template("aws/form.html", form=form, conn=conn)


@bp.get("/aws/connections/<int:conn_id>")
@login_required
def detail(conn_id):
    conn = owned_or_404(AwsConnection, conn_id, "user_id")
    return render_template("aws/detail.html", conn=conn)


@bp.post("/aws/connections/<int:conn_id>/verify")
@login_required
@limiter.limit("10 per minute")
def verify(conn_id):
    conn = owned_or_404(AwsConnection, conn_id, "user_id")
    report = aws.verify_connection(credentials(conn), conn.default_region, conn.key_pair_name, conn.pem_path)
    conn.status = report["status"]
    conn.verify_report = report
    conn.account_id, conn.iam_arn = report["account_id"], report["iam_arn"]
    conn.last_verified_at = utcnow()
    db.session.commit()
    activity.record(current_user.id, "aws_connection", f"Verified AWS connection '{conn.name}': {conn.status}",
                    status="success" if conn.status == "verified" else "failed")
    flash("All checks passed." if conn.status == "verified" else "Some checks failed — see below.",
          "success" if conn.status == "verified" else "danger")
    return redirect(url_for("aws_connections.detail", conn_id=conn.id))


@bp.post("/aws/connections/<int:conn_id>/delete")
@login_required
def delete(conn_id):
    conn = owned_or_404(AwsConnection, conn_id, "user_id")
    in_use = Environment.query.filter_by(aws_connection_id=conn.id, destroyed_at=None).count()
    if in_use:
        flash(f"This connection is used by {in_use} live environment(s). Destroy them first.", "danger")
        return redirect(url_for("aws_connections.detail", conn_id=conn.id))
    db.session.delete(conn)
    db.session.commit()
    activity.record(current_user.id, "aws_connection", f"Deleted AWS connection '{conn.name}'")
    flash("AWS connection deleted.", "info")
    return redirect(url_for("aws_connections.index"))


@bp.get("/api/aws/connections/<int:conn_id>/meta")
@login_required
@limiter.limit("30 per minute")
def meta(conn_id):
    """Dropdown data for the EC2 configuration form: regions, instance types, key pairs, subnets."""
    conn = owned_or_404(AwsConnection, conn_id, "user_id")
    region = request.args.get("region") or conn.default_region
    key = (conn.id, region)
    cached = _META_CACHE.get(key)
    if cached and time.time() - cached[0] < 300:
        return jsonify(cached[1])
    try:
        sess = aws.session(credentials(conn), region)
        data = {"region": region, "regions": aws.list_regions(sess), "instance_types": aws.list_instance_types(sess),
                "key_pairs": aws.list_key_pairs(sess), "subnets": aws.list_subnets(sess),
                "os_images": [{"id": k, "label": v["label"]} for k, v in aws.OS_IMAGES.items()]}
    except aws.AwsError as exc:
        return api_error(exc.code, str(exc), 502)
    _META_CACHE[key] = (time.time(), data)
    return jsonify(data)
