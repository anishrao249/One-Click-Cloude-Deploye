<?php
$host = htmlspecialchars(gethostname(), ENT_QUOTES);
?>
<!DOCTYPE html>
<html>
<head><title>DeployEase PHP sample</title></head>
<body>
  <h1>Hello from DeployEase (PHP <?= PHP_VERSION ?>)</h1>
  <p>Served by <?= $host ?></p>
</body>
</html>
