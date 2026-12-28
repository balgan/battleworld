<div class="page-head">
  <div>
    <h1><?= e(vocab_uc('customer', true)) ?></h1>
    <p><?= number_format($pg['total']) ?> <?= e(vocab('customer', $pg['total'] !== 1)) ?><?= $q !== '' ? ' matching “' . e($q) . '”' : ' on file' ?></p>
  </div>
  <div class="actions">
    <a class="btn secondary" href="/admin/customers/export"><?= icon('download') ?> Export CSV</a>
  </div>
</div>

<div class="card">
  <form class="filters" method="get" action="/admin/customers">
    <div class="grow"><input type="search" name="q" value="<?= e($q) ?>" placeholder="Name, <?= e(site('profile.portal.customer.id_label')) ?>, email, phone, city or tax ID"></div>
    <button class="btn" type="submit"><?= icon('search') ?> Search</button>
    <?php if ($q !== ''): ?><a class="btn secondary" href="/admin/customers">Clear</a><?php endif; ?>
  </form>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr>
          <th><?= e(vocab_uc('customer')) ?></th><th><?= e(site('profile.portal.customer.id_label')) ?></th><th>Contact</th><th>Location</th>
          <th class="num"><?= e(vocab_uc('record', true)) ?></th><th class="num">Balance</th><th>Portal login</th>
        </tr></thead>
        <tbody>
          <?php foreach ($rows as $c): ?>
            <tr>
              <td class="primary">
                <div class="cell-user">
                  <span class="avatar soft"><?= e(initials($c['display_name'])) ?></span>
                  <span><a href="/admin/customers/view?id=<?= (int)$c['id'] ?>"><?= $c['display_name'] ?></a>
                    <span class="sub"><?= e(ucfirst($c['type'])) ?> &middot; since <?= e(fmt_date($c['created_at'])) ?></span></span>
                </div>
              </td>
              <td class="mono nowrap"><?= e($c['customer_no']) ?></td>
              <td><?= e($c['email']) ?><span class="sub"><?= e($c['phone']) ?></span></td>
              <td class="nowrap"><?= e($c['city']) ?>, <?= e($c['state']) ?></td>
              <td class="num"><?= (int)$c['record_count'] ?></td>
              <td class="num"><?= (float)$c['balance'] > 0 ? '<strong>' . e(money($c['balance'])) . '</strong>' : '<span class="muted">' . e(money(0)) . '</span>' ?></td>
              <td><?= $c['username'] ? e($c['username']) . '<span class="sub">' . ($c['last_login'] ? 'last seen ' . e(time_ago($c['last_login'])) : 'never signed in') . '</span>' : '<span class="muted">None</span>' ?></td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('users', 'No ' . vocab('customer', true) . ' found', 'Try a different name, number or email address.') ?>
  <?php endif; ?>
</div>
