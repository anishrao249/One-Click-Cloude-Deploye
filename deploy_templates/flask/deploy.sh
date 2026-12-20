# Flask: venv per release (so rollback is a symlink switch), Gunicorn on 127.0.0.1:$DE_PORT, Nginx on :80.
: "${DE_PORT:?}" "${DE_ENTRY:?}"
SERVICE="deployease-$DE_APP"

build_release() {
  stage "Creating Python virtual environment"
  python3 -m venv "$RELEASE_DIR/.venv"
  "$RELEASE_DIR/.venv/bin/pip" install --quiet --upgrade pip wheel
  stage "Installing requirements.txt"
  "$RELEASE_DIR/.venv/bin/pip" install --no-input -r "$RELEASE_DIR/requirements.txt"
  "$RELEASE_DIR/.venv/bin/pip" install --quiet gunicorn
  chown -R deployease:deployease "$RELEASE_DIR"
  secure_env deployease
}

configure_services() {
  cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=DeployEase application $DE_APP
After=network.target

[Service]
User=deployease
Group=deployease
WorkingDirectory=$APP_DIR/current
EnvironmentFile=$APP_DIR/shared/.env
ExecStart=$APP_DIR/current/.venv/bin/gunicorn --workers 2 --bind 127.0.0.1:$DE_PORT --access-logfile - $DE_ENTRY
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable "$SERVICE" >/dev/null
  write_nginx_proxy
}

restart_app() {
  systemctl restart "$SERVICE"
  systemctl reload nginx
  if ! wait_for_port "$DE_PORT" 60; then
    journalctl -u "$SERVICE" -n 60 --no-pager || true
    fail "Gunicorn did not start listening on port $DE_PORT (entry point: $DE_ENTRY)"
  fi
}

run_deploy
