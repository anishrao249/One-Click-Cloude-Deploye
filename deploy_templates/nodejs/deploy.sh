# Node.js: node_modules per release, PM2 (as user deployease) on 127.0.0.1:$DE_PORT, Nginx on :80.
: "${DE_PORT:?}"

as_app() { sudo -u deployease -H bash -c "$1"; }

start_target() {
  # Prints how to start the app: "npm" if package.json has a start script, otherwise the main file.
  (cd "$APP_DIR/current" && node -e '
    const fs = require("fs"); const p = require("./package.json");
    if (p.scripts && p.scripts.start) { console.log("npm"); process.exit(0); }
    const c = [p.main, "server.js", "index.js", "app.js"].filter(Boolean).find(f => fs.existsSync(f));
    if (!c) { process.exit(1); } console.log(c);')
}

build_release() {
  secure_env deployease
  chown -R deployease:deployease "$RELEASE_DIR"
  stage "Installing npm dependencies"
  if [ -f "$RELEASE_DIR/package-lock.json" ]; then
    as_app "cd '$RELEASE_DIR' && npm ci --no-audit --no-fund"
  else
    as_app "cd '$RELEASE_DIR' && npm install --no-audit --no-fund"
  fi
  if (cd "$RELEASE_DIR" && node -e 'process.exit(require("./package.json").scripts?.build ? 0 : 1)'); then
    stage "Running npm run build"
    as_app "cd '$RELEASE_DIR' && set -a && . '$APP_DIR/shared/.env' && set +a && npm run build"
  fi
}

configure_services() {
  write_nginx_proxy
}

restart_app() {
  local target cmd
  target="$(start_target)" || fail "No start script or main file found in package.json"
  if [ "$target" = "npm" ]; then cmd="pm2 start npm --name '$DE_APP' -- start"; else cmd="pm2 start '$target' --name '$DE_APP'"; fi
  as_app "set -a && . '$APP_DIR/shared/.env' && set +a && cd '$APP_DIR/current' && \
          (pm2 delete '$DE_APP' >/dev/null 2>&1 || true) && $cmd && pm2 save"
  systemctl reload nginx
  if ! wait_for_port "$DE_PORT" 60 || ! app_responds; then
    as_app "pm2 logs '$DE_APP' --lines 60 --nostream" || true
    fail "The Node.js app did not start answering on port $DE_PORT (it must listen on process.env.PORT)"
  fi
}

diagnose_app() {
  log "PM2 status and log for $DE_APP:"
  as_app "pm2 status" || true
  as_app "pm2 logs '$DE_APP' --lines 40 --nostream" || true
}

run_deploy
