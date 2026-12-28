<h2>Reset your password</h2>
<p class="sub">Enter your username and we will email you a link to choose a new password.</p>

<?php if ($error !== ''): ?>
  <div class="alert alert-error"><?= icon('alert') ?><div><?= e($error) ?></div></div>
<?php endif; ?>
<?php if ($sent !== ''): ?>
  <div class="alert alert-success"><?= icon('check') ?><div><?= e($sent) ?></div></div>
<?php endif; ?>

<div class="card">
  <div class="card-body">
    <form method="post" action="/forgot">
      <div class="field">
        <label for="username">Username</label>
        <input type="text" id="username" name="username" value="<?= e($username) ?>" autofocus required>
      </div>
      <button class="btn block" type="submit">Email me a reset link</button>
    </form>
  </div>
</div>
<p class="auth-foot"><a href="/login">&lsaquo; Back to sign in</a></p>
