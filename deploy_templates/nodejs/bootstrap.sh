base_bootstrap
stage "Installing Node.js 22 LTS, PM2 and Nginx"
if ! command -v node >/dev/null 2>&1 || ! node --version | grep -q '^v22\.'; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
  apt_install nodejs
fi
apt_install nginx build-essential
npm install -g pm2 --no-audit --no-fund
env PATH="$PATH:/usr/bin" pm2 startup systemd -u deployease --hp /home/deployease >/dev/null
systemctl enable pm2-deployease >/dev/null 2>&1 || true
rm -f /etc/nginx/sites-enabled/default
systemctl enable nginx
systemctl restart nginx
mark_bootstrapped
