<h2>Create your account</h2>
<p class="sub">Set up online access as <?= e(a_or_an(vocab('customer'))) ?> <?= e(vocab('customer')) ?> of <?= e(site('company.name')) ?>.</p>

<?php if ($errors): ?>
  <div class="alert alert-error"><?= icon('alert') ?><div><ul><?php foreach ($errors as $err): ?><li><?= e($err) ?></li><?php endforeach; ?></ul></div></div>
<?php endif; ?>

<div class="card">
  <div class="card-body">
    <form method="post" action="/register">
      <?php if ($kind === 'mixed'): ?>
        <div class="field">
          <label for="type">Account type</label>
          <select id="type" name="type">
            <option value="individual"<?= $form['type'] === 'individual' ? ' selected' : '' ?>>Individual</option>
            <option value="business"<?= $form['type'] === 'business' ? ' selected' : '' ?>>Business</option>
          </select>
        </div>
      <?php endif; ?>
      <?php if ($kind !== 'individual'): ?>
        <div class="field">
          <label for="company_name">Company name<?= $kind === 'mixed' ? ' (business accounts)' : '' ?></label>
          <input type="text" id="company_name" name="company_name" value="<?= e($form['company_name']) ?>">
        </div>
      <?php endif; ?>
      <div class="form-row">
        <div class="field">
          <label for="first_name">First name</label>
          <input type="text" id="first_name" name="first_name" value="<?= e($form['first_name']) ?>" required>
        </div>
        <div class="field">
          <label for="last_name">Last name</label>
          <input type="text" id="last_name" name="last_name" value="<?= e($form['last_name']) ?>" required>
        </div>
      </div>
      <div class="form-row">
        <div class="field">
          <label for="email">Email</label>
          <input type="email" id="email" name="email" value="<?= e($form['email']) ?>" required>
        </div>
        <div class="field">
          <label for="phone">Phone</label>
          <input type="tel" id="phone" name="phone" value="<?= e($form['phone']) ?>">
        </div>
      </div>
      <?php if ($kind !== 'business'): ?>
        <div class="field">
          <label for="dob">Date of birth</label>
          <input type="date" id="dob" name="dob" value="<?= e($form['dob']) ?>">
        </div>
      <?php endif; ?>
      <div class="field">
        <label for="username">Choose a username</label>
        <input type="text" id="username" name="username" value="<?= e($form['username']) ?>" autocomplete="username" required>
      </div>
      <div class="form-row">
        <div class="field">
          <label for="password">Password</label>
          <input type="password" id="password" name="password" autocomplete="new-password" required>
        </div>
        <div class="field">
          <label for="password_confirm">Confirm password</label>
          <input type="password" id="password_confirm" name="password_confirm" autocomplete="new-password" required>
        </div>
      </div>
      <div class="field">
        <label class="check"><input type="checkbox" name="terms" value="1" required>
          <span>I agree to the <a href="<?= e(site('company.urls.www', '')) ?>/terms">terms of use</a> and
          <a href="<?= e(site('company.urls.www', '')) ?>/privacy">privacy notice</a>.</span></label>
      </div>
      <button class="btn block" type="submit">Create account</button>
    </form>
  </div>
</div>
<p class="auth-foot">Already registered? <a href="/login"><strong>Sign in</strong></a></p>
