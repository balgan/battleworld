<?php if ($invalid): ?>
  <h2>This link has expired</h2>
  <p class="sub">Password reset links can be used until midnight on the day they are requested. Request a new one to continue.</p>
  <a class="btn block" href="/forgot">Request a new link</a>
  <p class="auth-foot" style="margin-top:16px"><a href="/login">&lsaquo; Back to sign in</a></p>
<?php else: ?>
  <h2>Choose a new password</h2>
  <p class="sub">Setting a new password for <strong><?= e($username) ?></strong>.</p>
  <?php if ($error !== ''): ?>
    <div class="alert alert-error"><?= icon('alert') ?><div><?= e($error) ?></div></div>
  <?php endif; ?>
  <div class="card">
    <div class="card-body">
      <form method="post" action="/reset">
        <input type="hidden" name="user" value="<?= e($username) ?>">
        <input type="hidden" name="token" value="<?= e($token) ?>">
        <div class="field">
          <label for="password">New password</label>
          <input type="password" id="password" name="password" autocomplete="new-password" autofocus required>
        </div>
        <div class="field">
          <label for="password_confirm">Confirm new password</label>
          <input type="password" id="password_confirm" name="password_confirm" autocomplete="new-password" required>
        </div>
        <button class="btn block" type="submit">Save password</button>
      </form>
    </div>
  </div>
<?php endif; ?>
