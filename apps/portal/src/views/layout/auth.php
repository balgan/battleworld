<?php
/** Sign-in, registration and password recovery layout. */
$points = array(
    'View and manage your ' . vocab('record', true),
    'Pay ' . vocab('invoice', true) . ' and keep a card on file',
    'Upload documents and message our team securely',
);
if (has_secondary()) {
    array_splice($points, 1, 0, array('See your ' . vocab('secondary_record', true) . ' as soon as they are ready'));
}
?>
<!doctype html>
<html lang="en">
<head>
<?php require __DIR__ . '/_head.php'; ?>
</head>
<body>
<div class="auth">
  <section class="auth-brand">
    <a class="brand" href="<?= e(site('company.urls.www', '/')) ?>">
      <?= logo_svg(44, 'light') ?>
      <span><strong><?= e(site('company.name')) ?></strong><small><?= e(site('company.tagline', '')) ?></small></span>
    </a>
    <div>
      <h1><?= e(site('profile.portal.tagline')) ?></h1>
      <p class="lead"><?= e(site('profile.portal.login_blurb')) ?></p>
      <ul class="auth-points">
        <?php foreach ($points as $point): ?>
          <li><span class="tick"><?= icon('check', 15) ?></span><?= e($point) ?></li>
        <?php endforeach; ?>
      </ul>
    </div>
    <div class="legal">
      &copy; <?= date('Y') ?> <?= e(site('company.legal_name', site('company.name'))) ?> &middot;
      <?= e(site('company.hq.street', '')) ?>, <?= e(site('company.hq.city', '')) ?>, <?= e(site('company.hq.state', '')) ?> <?= e(site('company.hq.zip', '')) ?>
    </div>
  </section>
  <section class="auth-form">
    <div class="auth-card<?= !empty($wide) ? ' wide' : '' ?>">
      <?php require __DIR__ . '/_flash.php'; ?>
      <?= $content ?>
      <div class="auth-note"><?= icon('lock', 14) ?> Protected connection &middot; Need help? <a href="mailto:<?= e(site('company.emails.support')) ?>"><?= e(site('company.emails.support')) ?></a></div>
    </div>
  </section>
</div>
<?= debug_panel() ?>
</body>
</html>
