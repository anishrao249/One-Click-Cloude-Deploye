base_bootstrap
stage "Installing Python and Nginx"
apt_install python3 python3-venv python3-pip python3-dev build-essential nginx
rm -f /etc/nginx/sites-enabled/default
systemctl enable nginx
systemctl restart nginx
mark_bootstrapped
