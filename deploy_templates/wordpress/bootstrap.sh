php_bootstrap
apt_install php-imagick || log "php-imagick not available; continuing"
systemctl restart apache2
mark_bootstrapped
