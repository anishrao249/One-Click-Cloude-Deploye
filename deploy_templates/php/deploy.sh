# Plain PHP served by Apache from the release root.
build_release() {
  maybe_local_mysql
  composer_install_if_needed
  chown -R www-data:www-data "$RELEASE_DIR"
  secure_env www-data
}

configure_services() {
  write_apache_vhost "$APP_DIR/current"
}

restart_app() {
  # Full restart (not reload) so mod_php's opcache does not serve the previous release.
  systemctl restart apache2
}

run_deploy
