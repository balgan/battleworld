<?php
/** Back-office layout. */
$me = current_user();
$nav = isset($nav) ? $nav : '';
$unreadNav = (int)db_value('SELECT COUNT(*) FROM messages WHERE NOT from_staff AND NOT is_read');
$items = array(
    array('dashboard', '/admin', 'chart', 'Overview'),
    array('customers', '/admin/customers', 'users', vocab_uc('customer', true)),
    array('records', '/admin/records', 'calendar', vocab_uc('record', true)),
);
if (has_secondary()) {
    $items[] = array('secondary', '/admin/records?kind=secondary', 'layers', vocab_uc('secondary_record', true));
}
$items[] = array('invoices', '/admin/invoices', 'receipt', vocab_uc('invoice', true));
$items[] = array('messages', '/admin/messages', 'mail', 'Message inbox');
$items[] = array('documents', '/admin/documents', 'folder', 'Document review');
$items[] = array('audit', '/admin/audit', 'list', 'Audit log');
$system = array(
    array('users', '/admin/users', 'user', 'Users'),
    array('settings', '/admin/settings', 'settings', 'Settings'),
    array('tools', '/admin/tools', 'tool', 'System tools'),
);
$meName = $me ? ($me['full_name'] ? $me['full_name'] : $me['username']) : '';
?>
<!doctype html>
<html lang="en">
<head>
<?php require __DIR__ . '/_head.php'; ?>
</head>
<body class="density-<?= e(prefs()->density()) ?> is-admin">
<div class="shell">
  <aside class="sidebar dark" id="sidebar">
    <a class="brand" href="/admin">
      <?= logo_svg(38, 'light') ?>
      <span><strong><?= e(site('profile.portal.admin_title', 'Administration')) ?></strong><small><?= e(site('company.name')) ?></small></span>
    </a>
    <nav class="nav">
      <?php foreach ($items as $item): ?>
        <a href="<?= e($item[1]) ?>" class="<?= $nav === $item[0] ? 'active' : '' ?>">
          <?= icon($item[2]) ?> <?= e($item[3]) ?>
          <?php if ($item[0] === 'messages' && $unreadNav > 0): ?><span class="badge"><?= $unreadNav ?></span><?php endif; ?>
        </a>
      <?php endforeach; ?>
      <?php if (is_admin($me)): ?>
        <div class="nav-label">System</div>
        <?php foreach ($system as $item): ?>
          <a href="<?= e($item[1]) ?>" class="<?= $nav === $item[0] ? 'active' : '' ?>"><?= icon($item[2]) ?> <?= e($item[3]) ?></a>
        <?php endforeach; ?>
      <?php endif; ?>
      <?php if ($me && $me['customer_id']): ?>
        <div class="nav-label">Portal</div>
        <a href="/dashboard"><?= icon('external') ?> Back to <?= e(site('profile.portal.name')) ?></a>
      <?php endif; ?>
    </nav>
    <div class="sidebar-foot">
      <div class="help-card">
        <strong>Internal use only</strong>
        Access is logged. Report problems to
        <a href="mailto:<?= e(site('company.emails.helpdesk', site('company.emails.support'))) ?>"><?= e(site('company.emails.helpdesk', site('company.emails.support'))) ?></a>
      </div>
    </div>
  </aside>
  <div class="main">
    <header class="topbar">
      <button class="menu-toggle" type="button" aria-label="Menu" onclick="document.body.classList.toggle('nav-open')"><?= icon('menu', 20) ?></button>
      <form class="searchbox" action="/admin/customers" method="get" role="search">
        <?= icon('search', 17) ?>
        <input type="search" name="q" placeholder="Find <?= e(a_or_an(vocab('customer'))) ?> <?= e(vocab('customer')) ?> by name, number or email" aria-label="Search <?= e(vocab('customer', true)) ?>">
      </form>
      <span class="topbar-spacer"></span>
      <span class="env-tag">Staff</span>
      <div class="usermenu">
        <div class="who">
          <strong><?= e($meName) ?></strong>
          <small><?= e($me ? ucfirst($me['role']) : '') ?></small>
        </div>
        <span class="avatar"><?= e(initials($meName)) ?></span>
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
