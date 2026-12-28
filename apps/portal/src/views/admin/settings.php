<?php
$groups = array(
    'General' => array('site_name', 'support_email', 'maintenance_mode', 'max_upload_mb'),
    'Outbound mail' => array('smtp_host', 'smtp_user', 'smtp_password'),
    'Directory (LDAP)' => array('ldap_host', 'ldap_bind_user', 'ldap_bind_password'),
    'Integrations' => array('internal_api_url', 'internal_api_key', 'jwt_secret'),
    'Backups' => array('backup_bucket', 'backup_schedule'),
);
$values = array();
foreach ($rows as $row) {
    $values[$row['key']] = $row['value'];
}
$placed = array();
?>
<div class="page-head">
  <div><h1>Settings</h1><p>Portal configuration stored in the database. Changes apply immediately.</p></div>
</div>

<form method="post" action="/admin/settings">
  <?php foreach ($groups as $label => $keys): ?>
    <?php $present = array_values(array_filter($keys, function ($k) use ($values) { return array_key_exists($k, $values); })); ?>
    <?php if (!$present) { continue; } ?>
    <div class="card">
      <div class="card-head"><h2><?= e($label) ?></h2></div>
      <div class="card-body flush">
        <table class="kv">
          <?php foreach ($present as $key): $placed[$key] = true; ?>
            <tr><td><label for="s_<?= e($key) ?>" style="margin:0" class="mono"><?= e($key) ?></label></td>
              <td><input type="text" id="s_<?= e($key) ?>" name="settings[<?= e($key) ?>]" value="<?= e($values[$key]) ?>" class="mono" spellcheck="false"></td></tr>
          <?php endforeach; ?>
        </table>
      </div>
    </div>
  <?php endforeach; ?>
  <?php $other = array_diff_key($values, $placed); ?>
  <?php if ($other): ?>
    <div class="card">
      <div class="card-head"><h2>Other</h2></div>
      <div class="card-body flush">
        <table class="kv">
          <?php foreach ($other as $key => $value): ?>
            <tr><td><label for="s_<?= e($key) ?>" style="margin:0" class="mono"><?= e($key) ?></label></td>
              <td><input type="text" id="s_<?= e($key) ?>" name="settings[<?= e($key) ?>]" value="<?= e($value) ?>" class="mono" spellcheck="false"></td></tr>
          <?php endforeach; ?>
        </table>
      </div>
    </div>
  <?php endif; ?>
  <div class="form-actions"><button class="btn" type="submit">Save settings</button><span class="muted">Portal v<?= e(APP_VERSION) ?> build <?= e(APP_BUILD) ?> &middot; PHP <?= e(PHP_VERSION) ?> &middot; database <?= e(DB_NAME) ?> on <?= e(DB_HOST) ?></span></div>
</form>
