<?php
/** Stand-alone error page (also used before a layout can be rendered). */
$home = !empty($_SESSION['uid']) ? '/' : '/login';
?>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= e($title) ?> &middot; <?= e(site('profile.portal.name', 'Portal')) ?></title>
<style><?= theme_css_vars() ?></style>
<link rel="stylesheet" href="/assets/app.css?v=<?= e(APP_BUILD) ?>">
</head>
<body>
<div class="error-page">
  <div class="box">
    <div class="code"><?= (int)$status ?></div>
    <h1><?= e($title) ?></h1>
    <p class="muted" style="font-size:15px"><?= e($message) ?></p>
    <?php if ($detail !== ''): ?>
      <pre class="console"><?= e($detail) ?></pre>
    <?php endif; ?>
    <p style="margin-top:20px">
      <a class="btn" href="<?= e($home) ?>">Back to <?= e(site('profile.portal.name', 'the portal')) ?></a>
      <a class="btn secondary" href="mailto:<?= e(site('company.emails.support', '')) ?>">Contact support</a>
    </p>
    <p class="muted">Reference <?= e($GLOBALS['request_id']) ?></p>
  </div>
</div>
</body>
</html>
