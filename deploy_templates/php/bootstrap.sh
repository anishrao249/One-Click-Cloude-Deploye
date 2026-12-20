php_bootstrap
apt_install mysql-client-core-8.0 || apt_install default-mysql-client
systemctl restart apache2
mark_bootstrapped
