<div class="page-head">
  <div><h1>System tools</h1><p>Diagnostics for connectivity, integrations and backups.</p></div>
</div>

<nav class="tabs">
  <a class="<?= $tab === 'ping' ? 'active' : '' ?>" href="/admin/tools?tab=ping"><?= icon('activity', 16) ?> Connectivity test</a>
  <a class="<?= $tab === 'webhook' ? 'active' : '' ?>" href="/admin/tools?tab=webhook"><?= icon('link', 16) ?> Integration tester</a>
  <a class="<?= $tab === 'backup' ? 'active' : '' ?>" href="/admin/tools?tab=backup"><?= icon('database', 16) ?> Database backup</a>
</nav>

<?php if ($tab === 'ping'): ?>
  <div class="card">
    <div class="card-head"><h2>Connectivity test</h2><span class="muted">Checks that the portal server can reach a host</span></div>
    <div class="card-body">
      <form method="post" action="/admin/tools/ping" class="form-actions" style="margin:0 0 4px">
        <div style="flex:1;min-width:240px"><input type="text" name="host" value="<?= e($host) ?>" placeholder="Hostname or IP address, e.g. <?= e(DB_HOST) ?>" required></div>
        <button class="btn" type="submit"><?= icon('activity') ?> Ping</button>
      </form>
      <p class="muted" style="margin:8px 0 0">Common targets: database <span class="mono"><?= e(DB_HOST) ?></span>, mail relay <span class="mono"><?= e(SMTP_HOST) ?></span>, directory <span class="mono"><?= e(LDAP_HOST) ?></span>.</p>
      <?php if ($pingOutput !== null): ?>
        <h3 style="margin:18px 0 8px">Result</h3>
        <pre class="console"><?= e($pingOutput) ?></pre>
      <?php endif; ?>
    </div>
  </div>
<?php elseif ($tab === 'webhook'): ?>
  <div class="card">
    <div class="card-head"><h2>Integration tester</h2><span class="muted">Sends a request from the portal server and shows the response</span></div>
    <div class="card-body">
      <form method="post" action="/admin/tools/webhook">
        <div class="form-row" style="grid-template-columns:140px 1fr">
          <div class="field"><label for="method">Method</label>
            <select id="method" name="method">
              <?php foreach (array('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD') as $m): ?><option<?= $hook['method'] === $m ? ' selected' : '' ?>><?= $m ?></option><?php endforeach; ?>
            </select></div>
          <div class="field"><label for="url">URL</label>
            <input type="text" id="url" name="url" value="<?= e($hook['url']) ?>" placeholder="<?= e(rtrim(INTERNAL_API_URL, '/')) ?>/health" required></div>
        </div>
        <div class="form-row">
          <div class="field"><label for="headers">Request headers</label>
            <textarea id="headers" name="headers" rows="4" class="mono" placeholder="X-API-Key: ...&#10;Accept: application/json" spellcheck="false"><?= e($hook['headers']) ?></textarea>
            <div class="hint">One header per line.</div></div>
          <div class="field"><label for="body">Request body</label>
            <textarea id="body" name="body" rows="4" class="mono" placeholder='{"event": "test"}' spellcheck="false"><?= e($hook['body']) ?></textarea></div>
        </div>
        <button class="btn" type="submit"><?= icon('link') ?> Send request</button>
      </form>

      <?php if ($hookResult !== null): ?>
        <h3 style="margin:22px 0 8px">Response</h3>
        <?php if (!$hookResult['ok']): ?>
          <div class="alert alert-error"><?= icon('alert') ?><div>Request failed: <?= e($hookResult['error']) ?></div></div>
        <?php else: ?>
          <p><span class="pill pill-<?= $hookResult['status'] >= 200 && $hookResult['status'] < 300 ? 'ok' : ($hookResult['status'] >= 400 ? 'bad' : 'warn') ?>">HTTP <?= (int)$hookResult['status'] ?></span>
            <span class="muted">&nbsp;<?= e($hookResult['url']) ?> &middot; <?= e($hookResult['ip']) ?> &middot; <?= (int)$hookResult['ms'] ?> ms &middot; <?= number_format(strlen($hookResult['body'])) ?> bytes</span></p>
          <h4 class="muted" style="margin:12px 0 6px">Headers</h4>
          <pre class="console"><?= e($hookResult['headers']) ?></pre>
          <h4 class="muted" style="margin:12px 0 6px">Body</h4>
          <pre class="console"><?= e($hookResult['body']) ?></pre>
        <?php endif; ?>
      <?php endif; ?>
    </div>
  </div>
<?php else: ?>
  <div class="grid main-side">
    <div class="card">
      <div class="card-head"><h2>Backup files</h2><span class="muted">storage/backups</span></div>
      <?php if ($backups): ?>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>File</th><th>Size</th><th>Created (UTC)</th><th></th></tr></thead>
            <tbody>
              <?php foreach ($backups as $b): ?>
                <tr>
                  <td class="primary mono"><?= e($b['name']) ?></td>
                  <td><?= e(fmt_bytes($b['size'])) ?></td>
                  <td class="nowrap"><?= e(date('Y-m-d H:i:s', $b['mtime'])) ?></td>
                  <td class="num"><a class="btn ghost sm" href="/admin/tools/backup/download?file=<?= e(urlencode($b['name'])) ?>"><?= icon('download', 16) ?> Download</a></td>
                </tr>
              <?php endforeach; ?>
            </tbody>
          </table>
        </div>
      <?php else: ?>
        <?= empty_state('database', 'No backups yet', 'Run a backup to write the ' . vocab('customer') . ' table to disk.') ?>
      <?php endif; ?>
    </div>
    <div class="card">
      <div class="card-head"><h2>Run a backup</h2></div>
      <div class="card-body">
        <p class="muted">Writes the <?= e(vocab('customer')) ?> table, including payment details, as CSV on the portal server.</p>
        <dl class="dl one" style="margin-bottom:16px">
          <div><dt>Schedule</dt><dd class="mono"><?= e((string)db_value("SELECT value FROM settings WHERE key = 'backup_schedule'")) ?></dd></div>
          <div><dt>Off-site copy</dt><dd class="mono"><?= BACKUP_BUCKET !== '' ? 'gs://' . e(BACKUP_BUCKET) : 'Not configured' ?></dd></div>
        </dl>
        <form method="post" action="/admin/tools/backup">
          <button class="btn block" type="submit"><?= icon('database') ?> Back up now</button>
        </form>
      </div>
    </div>
  </div>
<?php endif; ?>
