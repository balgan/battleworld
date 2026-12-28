<footer class="footer">
  <span>&copy; <?= date('Y') ?> <?= e(rtrim(site('company.legal_name', site('company.name')), '.')) ?>. All rights reserved.</span>
  <span>
    <a href="<?= e(site('company.urls.www', '/')) ?>/privacy">Privacy</a> &middot;
    <a href="<?= e(site('company.urls.www', '/')) ?>/terms">Terms of use</a> &middot;
    <a href="mailto:<?= e(site('company.emails.support')) ?>">Support</a> &middot;
    <a href="/api/docs">API</a> &middot;
    Portal v<?= e(APP_VERSION) ?>
  </span>
</footer>
