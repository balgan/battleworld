<div class="page-head">
  <div><h1>Audit log</h1><p><?= number_format($pg['total']) ?> event<?= $pg['total'] === 1 ? '' : 's' ?><?= $filterUser !== '' ? ' for ' . e($filterUser) : '' ?></p></div>
</div>

<div class="card">
  <form class="filters" method="get" action="/admin/audit">
    <input type="text" name="user" value="<?= e($filterUser) ?>" placeholder="Username">
    <select name="action">
      <option value="">Any action</option>
      <?php foreach ($actions as $a): ?>
        <option value="<?= e($a['action']) ?>"<?= $filterAction === $a['action'] ? ' selected' : '' ?>><?= e($a['action']) ?> (<?= (int)$a['n'] ?>)</option>
      <?php endforeach; ?>
    </select>
    <button class="btn" type="submit">Filter</button>
    <?php if ($filterUser !== '' || $filterAction !== ''): ?><a class="btn secondary" href="/admin/audit">Clear</a><?php endif; ?>
  </form>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>Time (UTC)</th><th>User</th><th>Action</th><th>Detail</th><th>IP address</th><th>Client</th></tr></thead>
        <tbody>
          <?php foreach ($rows as $a): ?>
            <tr>
              <td class="nowrap mono"><?= e(substr($a['created_at'], 0, 19)) ?></td>
              <td><?php if ($a['username'] !== null && $a['username'] !== ''): ?><a href="/admin/audit?user=<?= e(urlencode($a['username'])) ?>"><?= e($a['username']) ?></a><?php else: ?><span class="muted">(anonymous)</span><?php endif; ?></td>
              <td><span class="pill pill-<?= strpos($a['action'], 'fail') !== false || strpos($a['action'], 'denied') !== false ? 'bad' : 'neutral' ?>"><?= e($a['action']) ?></span></td>
              <td><div class="truncate" title="<?= e($a['detail']) ?>"><?= e($a['detail']) ?></div></td>
              <td class="mono nowrap"><?= e($a['ip']) ?></td>
              <td><div class="truncate muted" style="max-width:220px" title="<?= e($a['user_agent']) ?>"><?= e($a['user_agent']) ?></div></td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('list', 'No events', 'Nothing has been recorded for this filter.') ?>
  <?php endif; ?>
</div>
