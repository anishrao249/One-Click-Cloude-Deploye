# Laravel: shared storage/, persistent APP_KEY, composer install, Apache serving public/.
ensure_app_key() {
  local envf="$APP_DIR/shared/.env" keyfile="$APP_DIR/shared/app_key"
  if ! grep -Eq "^APP_KEY='?base64:[A-Za-z0-9+/=]{20,}" "$envf"; then
    if [ ! -f "$keyfile" ]; then
      echo "base64:$(openssl rand -base64 32)" > "$keyfile"
      chmod 600 "$keyfile"
      log "Generated a persistent APP_KEY"
    fi
    sed -i '/^APP_KEY=/d' "$envf"
    echo "APP_KEY='$(cat "$keyfile")'" >> "$envf"
  fi
}

link_storage() {
  local shared="$APP_DIR/shared/storage"
  if [ ! -d "$shared" ]; then
    if [ -d "$RELEASE_DIR/storage" ]; then cp -a "$RELEASE_DIR/storage" "$shared"; else mkdir -p "$shared"; fi
  fi
  mkdir -p "$shared/app/public" "$shared/framework/cache/data" "$shared/framework/sessions" \
           "$shared/framework/views" "$shared/logs"
  rm -rf "$RELEASE_DIR/storage"
  ln -s "$shared" "$RELEASE_DIR/storage"
}

artisan() { (cd "$APP_DIR/current" && sudo -u www-data php artisan "$@"); }

build_release() {
  stage "Linking persistent storage"
  link_storage
  ensure_app_key
  maybe_local_mysql
  composer_install_if_needed
  mkdir -p "$RELEASE_DIR/bootstrap/cache"
  chown -R www-data:www-data "$RELEASE_DIR" "$APP_DIR/shared/storage"
  secure_env www-data
}

configure_services() {
  write_apache_vhost "$APP_DIR/current/public"
}

restart_app() {
  artisan storage:link >/dev/null 2>&1 || true
  artisan config:clear
  if grep -Eq "^DEPLOYEASE_RUN_MIGRATIONS='?true" "$APP_DIR/shared/.env"; then
    stage "Running database migrations"
    artisan migrate --force
  fi
  artisan optimize || log "artisan optimize failed; continuing without caches"
  systemctl restart apache2
}

run_deploy
