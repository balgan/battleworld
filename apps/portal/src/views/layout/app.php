<?php
/** Customer area layout. */
$me = current_user();
$meCustomer = $me && $me['customer_id'] ? customer_by_id($me['customer_id']) : null;
$unreadNav = $me && $me['customer_id']
    ? (int)db_value('SELECT COUNT(*) FROM messages WHERE customer_id = $1 AND from_staff AND NOT is_read', array((int)$me['customer_id']))
    : 0;
$nav = isset($nav) ? $nav : '';
$displayName = $meCustomer ? $meCustomer['display_name'] : ($me ? ($me['full_name'] ? $me['full_name'] : $me['username']) : '');
$items = array(
    array('dashboard', '/dashboard', 'home', 'Overview'),
    array('records', '/records', 'calendar', vocab_uc('record', true)),
);
if (has_secondary()) {
    $items[] = array('secondary', '/records?kind=secondary', 'layers', vocab_uc('secondary_record', true));
}
$items[] = array('invoices', '/invoices', 'receipt', vocab_uc('invoice', true));
$items[] = array('documents', '/documents', 'folder', 'Documents');
$items[] = array('messages', '/messages', 'mail', 'Messages');
?>
<!doctype html>
<html lang="en">
<head>
<?php require __DIR__ . '/_head.php'; ?>
</head>
<body class="density-<?= e(prefs()->density()) ?>">
<div class="shell">
  <aside class="sidebar" id="sidebar">
    <a class="brand" href="/dashboard">
      <?= logo_svg(38) ?>
      <span><strong><?= e(site('profile.portal.name')) ?></strong><small><?= e(site('company.name')) ?></small></span>
    </a>
    <nav class="nav">
      <?php foreach ($items as $item): ?>
        <a href="<?= e($item[1]) ?>" class="<?= $nav === $item[0] ? 'active' : '' ?>">
          <?= icon($item[2]) ?> <?= e($item[3]) ?>
          <?php if ($item[0] === 'messages' && $unreadNav > 0): ?><span class="badge"><?= $unreadNav ?></span><?php endif; ?>
        </a>
      <?php endforeach; ?>
      <div class="nav-label">Account</div>
      <a href="/profile" class="<?= $nav === 'profile' ? 'active' : '' ?>"><?= icon('user') ?> Profile &amp; security</a>
      <a href="/billing/payment-method" class="<?= $nav === 'billing' ? 'active' : '' ?>"><?= icon('card') ?> Payment method</a>
      <?php if (is_staff($me)): ?>
        <div class="nav-label">Staff</div>
        <a href="/admin"><?= icon('shield') ?> <?= e(site('profile.portal.admin_title', 'Administration')) ?></a>
      <?php endif; ?>
    </nav>
    <div class="sidebar-foot">
      <div class="help-card">
        <strong>Need a hand?</strong>
        Call <?= e(site('company.hq.phone', '')) ?> or email
        <a href="mailto:<?= e(site('company.emails.support')) ?>"><?= e(site('company.emails.support')) ?></a>
      </div>
    </div>
  </aside>
  <div class="main">
    <header class="topbar">
      <button class="menu-toggle" type="button" aria-label="Menu" onclick="document.body.classList.toggle('nav-open')"><?= icon('menu', 20) ?></button>
      <form class="searchbox" action="/search" method="get" role="search">
        <?= icon('search', 17) ?>
        <input type="search" name="q" value="<?= e(isset($q) ? $q : '') ?>" placeholder="Search <?= e(vocab('record', true)) ?>, <?= e(vocab('invoice', true)) ?>, documents..." aria-label="Search">
      </form>
      <span class="topbar-spacer"></span>
      <div class="usermenu">
        <div class="who">
          <strong><?= e($displayName) ?></strong>
          <small><?= $meCustomer ? e(customer_ref($meCustomer)) : e($me ? $me['role'] : '') ?></small>
        </div>
        <a class="avatar" href="/profile" title="Profile"><?= e(initials($displayName)) ?></a>
        <a class="icon-btn" href="/logout" title="Sign out" aria-label="Sign out"><?= icon('logout') ?></a>
      </div>
    </header>
    <main class="content">
      <?php require __DIR__ . '/_flash.php'; ?>
      <?= $content ?>
    </main>
    <?php require __DIR__ . '/_footer.php'; ?>
    <?= debug_panel() ?>
  </div>
</div>
<script src="/assets/app.js?v=<?= e(APP_BUILD) ?>"></script>
</body>
</html>
