<div class="page-head">
  <div><h1>Users</h1><p>Portal sign-ins for staff and <?= e(vocab('customer', true)) ?>.</p></div>
  <div class="actions chips">
    <?php foreach (array('team' => 'Team', 'admin' => 'Administrators', 'staff' => 'Staff', 'customer' => vocab_uc('customer', true)) as $key => $label): ?>
      <a class="chip<?= $role === $key ? ' active' : '' ?>" href="/admin/users?role=<?= e($key) ?>"><?= e($label) ?></a>
    <?php endforeach; ?>
  </div>
</div>

<div class="card">
  <form class="filters" method="get" action="/admin/users">
    <input type="hidden" name="role" value="<?= e($role) ?>">
    <div class="grow"><input type="search" name="q" value="<?= e($q) ?>" placeholder="Username, name or email"></div>
    <button class="btn" type="submit">Search</button>
  </form>
  <?php if ($rows): ?>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>User</th><th>Role</th><th>Last sign-in</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>
          <?php foreach ($rows as $u): $active = pg_bool($u['is_active']); ?>
            <tr>
              <td class="primary">
                <div class="cell-user"><span class="avatar soft"><?= e(initials($u['full_name'] ? $u['full_name'] : $u['username'])) ?></span>
                  <span><strong><?= e($u['username']) ?></strong><span class="sub"><?= e($u['full_name']) ?><?= $u['customer_no'] ? ' &middot; ' . e($u['customer_no']) : '' ?></span><span class="sub"><?= e($u['email']) ?></span></span></div>
              </td>
              <td>
                <form class="inline-form" method="post" action="/admin/users/save">
                  <input type="hidden" name="id" value="<?= (int)$u['id'] ?>"><input type="hidden" name="action" value="role">
                  <select name="role" aria-label="Role" onchange="this.form.submit()">
                    <?php foreach (array('customer', 'staff', 'admin') as $r): ?><option<?= $u['role'] === $r ? ' selected' : '' ?>><?= $r ?></option><?php endforeach; ?>
                  </select>
                </form>
              </td>
              <td class="nowrap"><?= e(fmt_datetime($u['last_login'], 'Never')) ?><?php if ((int)$u['failed_logins'] > 0): ?><span class="sub"><?= (int)$u['failed_logins'] ?> failed attempt<?= (int)$u['failed_logins'] === 1 ? '' : 's' ?></span><?php endif; ?></td>
              <td><span class="pill pill-<?= $active ? 'ok' : 'bad' ?>"><?= $active ? 'Active' : 'Deactivated' ?></span></td>
              <td class="nowrap">
                <form class="inline-form" method="post" action="/admin/users/save">
                  <input type="hidden" name="id" value="<?= (int)$u['id'] ?>"><input type="hidden" name="action" value="toggle">
                  <button class="btn secondary sm" type="submit"><?= $active ? 'Deactivate' : 'Activate' ?></button>
                </form>
                <form class="inline-form" method="post" action="/admin/users/save">
                  <input type="hidden" name="id" value="<?= (int)$u['id'] ?>"><input type="hidden" name="action" value="password">
                  <input type="password" name="password" placeholder="New password" aria-label="New password" style="width:118px">
                  <button class="btn secondary sm" type="submit">Set</button>
                </form>
              </td>
            </tr>
          <?php endforeach; ?>
        </tbody>
      </table>
    </div>
    <?= pager_html($pg) ?>
  <?php else: ?>
    <?= empty_state('user', 'No users found', 'Try another filter or search term.') ?>
  <?php endif; ?>
</div>


<div class="card">
  <div class="card-head"><h2>Add a team member</h2><span class="muted">Staff and administrator sign-ins for the back office</span></div>
  <div class="card-body">
    <form method="post" action="/admin/users/save" autocomplete="off" class="form-grid">
      <input type="hidden" name="action" value="create">
      <div class="field"><label for="nu_username">Username</label><input type="text" id="nu_username" name="username" required></div>
      <div class="field"><label for="nu_full_name">Full name</label><input type="text" id="nu_full_name" name="full_name"></div>
      <div class="field"><label for="nu_email">Email</label><input type="email" id="nu_email" name="email"></div>
      <div class="field"><label for="nu_role">Role</label><select id="nu_role" name="role"><option>staff</option><option>admin</option></select></div>
      <div class="field"><label for="nu_password">Password</label><input type="password" id="nu_password" name="password" autocomplete="new-password" required></div>
      <div class="field"><button class="btn block" type="submit"><?= icon('plus') ?> Create user</button></div>
    </form>
  </div>
</div>
