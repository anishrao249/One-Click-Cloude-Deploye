# DeployEase shared shell helpers. Prepended to every bootstrap/deploy script by the platform.
# Requires: DE_TEMPLATE, DE_TEMPLATE_VERSION (injected header). Runs as root on Ubuntu 24.04.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
DE_ROOT=/opt/deployease

log()   { echo "[deployease] $*"; }
stage() { echo "::stage::$*"; }
fail()  { echo "[deployease] ERROR: $*" >&2; exit 1; }

apt_update()  { apt-get -o DPkg::Lock::Timeout=600 update -y; }
apt_install() { apt-get -o DPkg::Lock::Timeout=600 install -y --no-install-recommends "$@"; }

ensure_swap() {
  # 1 GB micro instances run out of memory during composer/npm installs without swap.
  if ! swapon --show | grep -q '/swapfile'; then
    log "Creating 2 GB swap file"
    fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  fi
}

ensure_app_user() {
  id deployease >/dev/null 2>&1 || useradd --system --create-home --home-dir /home/deployease --shell /bin/bash deployease
}

base_bootstrap() {
  stage "Preparing server"
  mkdir -p "$DE_ROOT/apps" "$DE_ROOT/logs"
  ensure_swap
  apt_update
  apt_install ca-certificates curl tar gzip unzip openssl
  ensure_app_user
}

mark_bootstrapped() {
  rm -f "$DE_ROOT"/.bootstrap-"$DE_TEMPLATE"-*
  touch "$DE_ROOT/.bootstrap-$DE_TEMPLATE-$DE_TEMPLATE_VERSION"
  log "Server bootstrap for template $DE_TEMPLATE $DE_TEMPLATE_VERSION complete"
}

wait_for_port() {  # wait_for_port <port> <seconds>
  local port="$1" seconds="$2" i
  for i in $(seq 1 "$seconds"); do
    if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then return 0; fi
    sleep 1
  done
  return 1
}

app_responds() {  # app_responds: the app must answer HTTP on 127.0.0.1:$DE_PORT (any status) within ~20s
  local i code
  for i in $(seq 1 10); do
    sleep 2
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$DE_PORT/" || true)"
    if [ -n "$code" ] && [ "$code" != "000" ]; then
      log "Application answered locally with HTTP $code"
      return 0
    fi
  done
  return 1
}

diagnose_app() {  # default diagnostics; templates override this with their own service logs
  log "Recent web server errors:"
  tail -n 30 /var/log/nginx/error.log 2>/dev/null || true
  tail -n 30 "/var/log/apache2/deployease-$DE_APP-error.log" 2>/dev/null || true
}

# ----------------------------------------------------------------------------- release management
prepare_release() {
  mkdir -p "$APP_DIR/releases" "$APP_DIR/shared"
  rm -rf "$RELEASE_DIR"
  mkdir -p "$RELEASE_DIR"
  tar -xzf "$DE_ARTIFACT" -C "$RELEASE_DIR" --no-same-owner
  install -m 600 -o root -g root "$DE_ENV_FILE" "$APP_DIR/shared/.env"
  rm -f "$DE_ARTIFACT" "$DE_ENV_FILE"
  rm -f "$RELEASE_DIR/.env"
  ln -s "$APP_DIR/shared/.env" "$RELEASE_DIR/.env"
}

secure_env() {  # secure_env <group allowed to read .env>
  chown root:"$1" "$APP_DIR/shared/.env"
  chmod 640 "$APP_DIR/shared/.env"
}

activate_release() {
  ln -sfn "$RELEASE_DIR" "$APP_DIR/current.tmp"
  mv -Tf "$APP_DIR/current.tmp" "$APP_DIR/current"   # atomic switch
}

prune_releases() {
  local keep="${DE_KEEP:-5}" current old
  current="$(basename "$(readlink -f "$APP_DIR/current")")"
  for old in $(ls -1 "$APP_DIR/releases" | sort -n | head -n -"$keep"); do
    if [ -n "$old" ] && [ "$old" != "$current" ]; then
      rm -rf -- "${APP_DIR:?}/releases/$old"
      log "Pruned old release $old"
    fi
  done
}

maybe_local_mysql() {
  # Optional MySQL server on the same instance (Laravel / WordPress / PHP); credentials go to shared/.env.
  [ "${DE_LOCAL_MYSQL:-0}" = "1" ] || return 0
  local envf="$APP_DIR/shared/.env"
  if grep -Eq "^DB_HOST=" "$envf"; then
    log "DB_HOST is configured in DeployEase; skipping local MySQL setup"
    return 0
  fi
  if ! command -v mysqld >/dev/null 2>&1; then
    stage "Installing MySQL server"
    apt_install mysql-server
    systemctl enable --now mysql
  fi
  local db pwfile pw
  db="de_$(echo "$DE_APP" | tr '-' '_')"
  db="${db:0:32}"
  pwfile="$APP_DIR/shared/mysql_password"
  if [ ! -f "$pwfile" ]; then openssl rand -hex 24 > "$pwfile"; chmod 600 "$pwfile"; fi
  pw="$(cat "$pwfile")"
  mysql -uroot <<SQL
CREATE DATABASE IF NOT EXISTS \`$db\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS '$db'@'localhost' IDENTIFIED BY '$pw';
ALTER USER '$db'@'localhost' IDENTIFIED BY '$pw';
GRANT ALL PRIVILEGES ON \`$db\`.* TO '$db'@'localhost';
FLUSH PRIVILEGES;
SQL
  cat >> "$envf" <<EOF
DB_CONNECTION='mysql'
DB_HOST='127.0.0.1'
DB_PORT='3306'
DB_DATABASE='$db'
DB_USERNAME='$db'
DB_NAME='$db'
DB_USER='$db'
DB_PASSWORD='$pw'
EOF
  log "Local MySQL database '$db' is ready"
}

write_nginx_proxy() {
  cat > "/etc/nginx/sites-available/deployease-$DE_APP" <<EOF
server {
    listen 80 default_server;
    listen [::]:80 default_server;
    server_name _;
    client_max_body_size 50m;
    location / {
        proxy_pass http://127.0.0.1:$DE_PORT;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 120s;
    }
}
EOF
  rm -f /etc/nginx/sites-enabled/default
  ln -sfn "/etc/nginx/sites-available/deployease-$DE_APP" "/etc/nginx/sites-enabled/deployease-$DE_APP"
  nginx -t
}

write_apache_vhost() {  # write_apache_vhost <document root>
  cat > "/etc/apache2/sites-available/deployease-$DE_APP.conf" <<EOF
<VirtualHost *:80>
    DocumentRoot $1
    <Directory $DE_ROOT/apps/$DE_APP>
        Options FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>
    ErrorLog \${APACHE_LOG_DIR}/deployease-$DE_APP-error.log
    CustomLog \${APACHE_LOG_DIR}/deployease-$DE_APP-access.log combined
</VirtualHost>
EOF
  a2dissite -q 000-default >/dev/null 2>&1 || true
  a2ensite -q "deployease-$DE_APP" >/dev/null
  apache2ctl configtest
}

php_bootstrap() {  # Apache + PHP 8.3 + common extensions + Composer
  base_bootstrap
  stage "Installing Apache, PHP and Composer"
  apt_install apache2 php libapache2-mod-php php-cli php-mysql php-sqlite3 php-xml php-mbstring php-curl \
              php-zip php-gd php-bcmath php-intl composer git
  a2enmod rewrite >/dev/null
  systemctl enable apache2
}

composer_install_if_needed() {
  if [ -f "$RELEASE_DIR/composer.json" ]; then
    stage "Installing Composer dependencies"
    (cd "$RELEASE_DIR" && COMPOSER_ALLOW_SUPERUSER=1 composer install --no-dev --optimize-autoloader \
        --no-interaction --prefer-dist)
  fi
}

# ----------------------------------------------------------------------------- deploy entry point
# Templates define: build_release, configure_services, restart_app
run_deploy() {
  : "${DE_APP:?}" "${DE_RELEASE:?}"
  APP_DIR="$DE_ROOT/apps/$DE_APP"
  RELEASE_DIR="$APP_DIR/releases/$DE_RELEASE"
  case "${DE_ACTION:-deploy}" in
    deploy)
      stage "Extracting release $DE_RELEASE"
      prepare_release
      build_release
      stage "Activating release $DE_RELEASE"
      activate_release
      configure_services
      stage "Starting application"
      restart_app
      prune_releases
      log "Release $DE_RELEASE is live"
      ;;
    activate)
      [ -d "$RELEASE_DIR" ] || fail "Release $DE_RELEASE is no longer on the server"
      stage "Switching to release $DE_RELEASE"
      activate_release
      configure_services
      restart_app
      log "Release $DE_RELEASE is live again"
      ;;
    diagnose)
      diagnose_app || true
      ;;
    *) fail "Unknown action ${DE_ACTION}" ;;
  esac
}
