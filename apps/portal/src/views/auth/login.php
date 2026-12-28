<h2>Sign in to <?= e(site('profile.portal.name')) ?></h2>
<p class="sub">Welcome back. Enter your details to continue.</p>

<?php if (isset($_GET['signed_out'])): ?>
  <div class="alert alert-info"><?= icon('check') ?><div>You have been signed out.</div></div>
<?php endif; ?>
<?php if ($error !== ''): ?>
  <div class="alert alert-error"><?= icon('alert') ?><div><?= e($error) ?></div></div>
<?php endif; ?>

<div class="card">
  <div class="card-body">
    <form method="post" action="/login<?= $next !== '' ? '?next=' . e(urlencode($next)) : '' ?>" autocomplete="on">
      <div class="field">
        <label for="username">Username</label>
        <input type="text" id="username" name="username" value="<?= e($username) ?>" autofocus autocomplete="username" required>
      </div>
      <div class="field">
        <label for="password">Password</label>
        <input type="password" id="password" name="password" autocomplete="current-password" required>
      </div>
      <div class="auth-links">
        <label class="check"><input type="checkbox" name="remember" value="1"> Keep me signed in</label>
        <a href="/forgot">Forgot password?</a>
      </div>
      <input type="hidden" name="next" value="<?= e($next) ?>">
      <button class="btn block" type="submit">Sign in</button>
    </form>
  </div>
</div>

<p class="auth-foot">New to <?= e(site('profile.portal.name')) ?>? <a href="/register"><strong>Create an account</strong></a></p>
<p class="auth-foot" style="font-size:13px"><?= e(site('company.short_name', site('company.name'))) ?> staff sign in here with their portal username.</p>
