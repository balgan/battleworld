<?php
$isBusiness = $customer['type'] === 'business';
$fields = customer_fields();
?>
<div class="page-head">
  <div>
    <h1>Profile &amp; security</h1>
    <p>Keep your contact details up to date so we can reach you.</p>
  </div>
</div>

<?php if (!$own): ?>
  <div class="alert alert-info"><?= icon('eye') ?><div>You are viewing the profile for <?= e($customer['display_name']) ?> (<?= e($customer['customer_no']) ?>).</div></div>
<?php endif; ?>

<div class="grid main-side">
  <div class="stack">
    <div class="card">
      <div class="card-head"><h2>Contact details</h2></div>
      <div class="card-body">
        <form method="post" action="/profile">
          <input type="hidden" name="customer_id" value="<?= (int)$customer['id'] ?>">
          <?php if ($isBusiness): ?>
            <div class="field">
              <label for="company_name">Company name</label>
              <input type="text" id="company_name" name="company_name" value="<?= e($customer['company_name']) ?>">
            </div>
          <?php endif; ?>
          <div class="form-row">
            <div class="field">
              <label for="first_name"><?= $isBusiness ? 'Contact first name' : 'First name' ?></label>
              <input type="text" id="first_name" name="first_name" value="<?= e($customer['first_name']) ?>">
            </div>
            <div class="field">
              <label for="last_name"><?= $isBusiness ? 'Contact last name' : 'Last name' ?></label>
              <input type="text" id="last_name" name="last_name" value="<?= e($customer['last_name']) ?>">
            </div>
          </div>
          <div class="form-row">
            <div class="field">
              <label for="email">Email</label>
              <input type="email" id="email" name="email" value="<?= e($customer['email']) ?>">
            </div>
            <div class="field">
              <label for="phone">Phone</label>
              <input type="tel" id="phone" name="phone" value="<?= e($customer['phone']) ?>">
            </div>
          </div>
          <div class="field">
            <label for="street">Street address</label>
            <input type="text" id="street" name="street" value="<?= e($customer['street']) ?>">
          </div>
          <div class="form-row three">
            <div class="field">
              <label for="city">City</label>
              <input type="text" id="city" name="city" value="<?= e($customer['city']) ?>">
            </div>
            <div class="field">
              <label for="state">State</label>
              <input type="text" id="state" name="state" maxlength="2" value="<?= e($customer['state']) ?>">
            </div>
            <div class="field">
              <label for="zip">ZIP</label>
              <input type="text" id="zip" name="zip" value="<?= e($customer['zip']) ?>">
            </div>
          </div>
          <div class="form-actions">
            <button class="btn" type="submit">Save changes</button>
          </div>
        </form>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2><?= e(vocab_uc('customer')) ?> record</h2><span class="muted">To correct these details, <a href="/messages/compose">send us a message</a>.</span></div>
      <div class="card-body">
        <dl class="dl">
          <div><dt><?= e(site('profile.portal.customer.id_label')) ?></dt><dd class="mono"><?= e($customer['customer_no']) ?></dd></div>
          <div><dt><?= e(vocab_uc('customer')) ?> since</dt><dd><?= e(fmt_date($customer['created_at'])) ?></dd></div>
          <?php if (!$isBusiness): ?>
            <div><dt>Date of birth</dt><dd><?= e(fmt_date($customer['dob'])) ?></dd></div>
          <?php endif; ?>
          <div>
            <dt><?= e(tax_id_label($customer['type'])) ?></dt>
            <dd><?php if ($customer['tax_id']): ?><span class="secret" data-secret="<?= e($customer['tax_id']) ?>"><span class="mono"><?= e(mask_tail($customer['tax_id'])) ?></span><button type="button">Show</button></span><?php else: ?>Not on file<?php endif; ?></dd>
          </div>
          <?php foreach ($fields as $f): $value = isset($customer['extra'][$f['key']]) ? $customer['extra'][$f['key']] : ''; ?>
            <div>
              <dt><?= e($f['label']) ?></dt>
              <dd>
                <?php if (!empty($f['sensitive']) && $value !== ''): ?>
                  <span class="secret" data-secret="<?= e(fmt_field($value)) ?>"><span class="mono"><?= e(mask_tail(fmt_field($value))) ?></span><button type="button">Show</button></span>
                <?php else: ?>
                  <?= e(fmt_field($value)) ?>
                <?php endif; ?>
              </dd>
            </div>
          <?php endforeach; ?>
        </dl>
      </div>
    </div>
  </div>

  <div class="stack">
    <div class="card">
      <div class="card-body" style="display:flex;gap:14px;align-items:center">
        <span class="avatar lg"><?= e(initials($customer['display_name'])) ?></span>
        <div>
          <h2><?= e($customer['display_name']) ?></h2>
          <div class="muted"><?= $login ? 'Signed in as ' . e($login['username']) : 'No online access' ?></div>
          <?php if ($login && $login['last_login']): ?><div class="muted">Last sign-in <?= e(fmt_datetime($login['last_login'])) ?></div><?php endif; ?>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2>Payment method</h2><a class="link" href="/billing/payment-method">Manage</a></div>
      <div class="card-body">
        <?php if ($card): ?>
          <div class="paycard">
            <span class="chip-ico"><?= icon('card') ?></span>
            <div>
              <strong><?= e($card['brand']) ?> ending <?= e($card['last4']) ?></strong>
              <div class="muted">Expires <?= e($card['exp']) ?></div>
            </div>
          </div>
        <?php else: ?>
          <p class="muted" style="margin:0">No card on file. Add one to pay <?= e(vocab('invoice', true)) ?> in one click.</p>
        <?php endif; ?>
      </div>
    </div>

    <?php if ($own): ?>
    <div class="card" id="security">
      <div class="card-head"><h2>Change password</h2></div>
      <div class="card-body">
        <form method="post" action="/profile/password">
          <div class="field">
            <label for="current_password">Current password</label>
            <input type="password" id="current_password" name="current_password" autocomplete="current-password" required>
          </div>
          <div class="field">
            <label for="new_password">New password</label>
            <input type="password" id="new_password" name="new_password" autocomplete="new-password" required>
          </div>
          <div class="field">
            <label for="confirm_password">Confirm new password</label>
            <input type="password" id="confirm_password" name="confirm_password" autocomplete="new-password" required>
          </div>
          <button class="btn secondary" type="submit">Update password</button>
        </form>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><h2>Display preferences</h2></div>
      <div class="card-body">
        <form method="post" action="/preferences">
          <div class="field">
            <label for="per_page">Rows per page</label>
            <select id="per_page" name="per_page">
              <?php foreach (array(10, 25, 50, 100) as $n): ?>
                <option value="<?= $n ?>"<?= prefs()->perPage() === $n ? ' selected' : '' ?>><?= $n ?></option>
              <?php endforeach; ?>
            </select>
          </div>
          <div class="field">
            <label for="date_format">Date format</label>
            <select id="date_format" name="date_format">
              <?php foreach (UserPrefs::$dateFormats as $format => $sample): ?>
                <option value="<?= e($format) ?>"<?= prefs()->dateFormat() === $format ? ' selected' : '' ?>><?= e($sample) ?></option>
              <?php endforeach; ?>
            </select>
          </div>
          <div class="field">
            <label for="density">Table density</label>
            <select id="density" name="density">
              <option value="comfortable"<?= prefs()->density() === 'comfortable' ? ' selected' : '' ?>>Comfortable</option>
              <option value="compact"<?= prefs()->density() === 'compact' ? ' selected' : '' ?>>Compact</option>
            </select>
          </div>
          <button class="btn secondary" type="submit">Save preferences</button>
        </form>
      </div>
    </div>
    <?php endif; ?>
  </div>
</div>
