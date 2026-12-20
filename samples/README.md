# Sample applications

Minimal apps for trying DeployEase end to end. Zip a folder's **contents or the folder itself**; DeployEase
strips a single top-level folder automatically.

| Folder | Type | Settings |
|---|---|---|
| `flask-hello/` | Python Flask | port `8000`, entry point `app:app`, health path `/health` |
| `node-hello/` | Node.js | port `3000`, health path `/health` |
| `php-hello/` | PHP | — |

For **Laravel**, zip a project created with `composer create-project laravel/laravel` (you can leave out
`vendor/`). For **WordPress**, zip the folder from https://wordpress.org/latest.zip and keep "Install MySQL on
the instance" ticked.

PowerShell example:

```powershell
Compress-Archive -Path samples\flask-hello -DestinationPath flask-hello.zip
```

Each sample can be uploaded **once**: a second upload of the same files is blocked as a duplicate project.
Change a line to upload a new version.
