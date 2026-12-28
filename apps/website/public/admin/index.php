<?php
/**
 * Content manager: review website inquiries and edit the homepage announcement.
 */

require_once dirname(dirname(__DIR__)) . '/src/bootstrap.php';

define('ADMIN_USER', 'webadmin');
define('ADMIN_PASS', 'Battleworld#Web1');

session_set_cookie_params(0, '/', '', false, false);
session_start();

$view   = isset($_GET['view']) ? $_GET['view'] : 'dashboard';
$notice = '';
$error  = '';

if (isset($_GET['logout'])) {
    $_SESSION = array();
    session_destroy();
    redirect('/admin/');
}

if (is_post() && isset($_POST['username'])) {
    $username = isset($_POST['username']) ? $_POST['username'] : '';
    $password = isset($_POST['password']) ? $_POST['password'] : '';
    if ($username == ADMIN_USER && $password == ADMIN_PASS) {
        $_SESSION['admin'] = $username;
        $_SESSION['since'] = date('Y-m-d H:i');
        redirect('/admin/');
    }
    $error = 'The username or password is incorrect.';
}

$logged_in = !empty($_SESSION['admin']);

if ($logged_in && is_post() && isset($_POST['announcement'])) {
    announcement_set(trim($_POST['announcement']));
    $notice = 'The homepage announcement has been updated.';
    $view = 'announcement';
}

$contacts     = $logged_in ? csv_read('contact_submissions.csv') : array();
$subscribers  = $logged_in ? csv_read('newsletter.csv') : array();
$applications = $logged_in ? csv_read('applications.csv') : array();
$announcement = announcement_get();

$tabs = array(
    'dashboard'    => array('Overview', 'chart'),
    'submissions'  => array('Contact submissions', 'mail'),
    'newsletter'   => array('Newsletter list', 'users'),
    'applications' => array('Job applications', 'briefcase'),
    'announcement' => array('Homepage announcement', 'megaphone'),
);
if (!isset($tabs[$view])) {
    $view = 'dashboard';
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Content manager | <?php echo e($company['name']); ?></title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style><?php echo theme_css_vars($theme); ?></style>
<link rel="stylesheet" href="/assets/css/site.css">
<style>
  body { background: #f3f4f6; font-size: .960rem; }
  .adm-login { min-height: 100vh; display: grid; place-items: center; padding: 24px; }
  .adm-login__box { width: 100%; max-width: 400px; }
  .adm-login__box .logo { margin-bottom: 26px; }
  .adm-login h1 { font-size: 1.500rem; margin-bottom: .2em; }
  .adm-bar { background: var(--deep); color: #fff; }
  .adm-bar__inner { display: flex; align-items: center; justify-content: space-between; gap: 20px; min-height: 60px; }
  .adm-bar a { color: rgba(255, 255, 255, .85); text-decoration: none; font-size: .900rem; }
  .adm-bar a:hover { color: #fff; }
  .adm-bar__user { display: flex; align-items: center; gap: 18px; font-size: .900rem; color: rgba(255, 255, 255, .7); }
  .adm-bar .logo__word { font-size: 1.050rem; }
  .adm-bar small { margin-left: 12px; padding: 3px 9px; border: 1px solid rgba(255, 255, 255, .3); border-radius: 999px; font-size: .720rem; letter-spacing: .08em; text-transform: uppercase; }
  .adm { display: grid; grid-template-columns: 250px minmax(0, 1fr); gap: 28px; padding-block: 28px 64px; align-items: start; }
  .adm-nav { display: grid; gap: 4px; position: sticky; top: 20px; }
  .adm-nav a { display: flex; align-items: center; gap: 12px; padding: 11px 14px; border-radius: 8px; color: var(--ink-soft); text-decoration: none; font-weight: 600; }
  .adm-nav a:hover { background: #e5e7eb; color: var(--ink); }
  .adm-nav a[aria-current] { background: #fff; color: var(--link); box-shadow: var(--shadow-sm); }
  .adm-nav a span { margin-left: auto; font-size: .780rem; font-weight: 700; padding: 1px 8px; border-radius: 999px; background: #e5e7eb; color: var(--ink-soft); }
  .adm h1 { font-size: 1.600rem; }
  .adm-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 18px; flex-wrap: wrap; }
  .adm-head h1 { margin: 0; }
  .adm-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-bottom: 24px; }
  .adm-card { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 20px; }
  .adm-card b { display: block; font-family: var(--font-heading); font-size: 2rem; line-height: 1.1; color: var(--heading); }
  .adm-card span { color: var(--muted); font-size: .880rem; }
  .table td { font-size: .880rem; }
  .table td.msg { min-width: 280px; }
  @media (max-width: 860px) { .adm { grid-template-columns: 1fr; } .adm-nav { position: static; } .adm-cards { grid-template-columns: 1fr; } }
</style>
</head>
<body class="style-<?php echo e($theme['style']); ?>">

<?php if (!$logged_in) { ?>
<main class="adm-login">
  <div class="adm-login__box">
    <?php echo logo_html(); ?>
    <div class="panel">
      <h1>Content manager</h1>
      <p style="color:var(--muted)">Sign in to manage website content.</p>
      <?php if ($error !== '') { ?>
      <div class="alert alert--error" role="alert"><p><?php echo e($error); ?></p></div>
      <?php } ?>
      <form class="form" method="post" action="/admin/">
        <div class="field">
          <label for="username">Username</label>
          <input id="username" type="text" name="username" autocomplete="username" autofocus required>
        </div>
        <div class="field">
          <label for="password">Password</label>
          <input id="password" type="password" name="password" autocomplete="current-password" required>
        </div>
        <button type="submit" class="btn btn--primary btn--block">Sign in</button>
      </form>
    </div>
    <p style="text-align:center;margin-top:18px;font-size:.860rem;color:var(--muted)">Authorized <?php echo e($company['name']); ?> staff only. <a href="/">Back to website</a></p>
  </div>
</main>

<?php } else { ?>
<header class="adm-bar">
  <div class="container adm-bar__inner">
    <div style="display:flex;align-items:center"><?php echo logo_html('logo--inverse'); ?><small>Content manager</small></div>
    <div class="adm-bar__user">
      <span><?php echo icon('user', 'icon--sm'); ?> <?php echo e($_SESSION['admin']); ?></span>
      <a href="/" target="_blank">View site</a>
      <a href="/admin/?logout=1">Sign out</a>
    </div>
  </div>
</header>

<div class="container adm">
  <nav class="adm-nav" aria-label="Content manager">
    <?php
    $counts = array('submissions' => count($contacts), 'newsletter' => count($subscribers), 'applications' => count($applications));
    foreach ($tabs as $key => $tab) { ?>
    <a href="/admin/?view=<?php echo $key; ?>"<?php echo $view === $key ? ' aria-current="page"' : ''; ?>><?php echo icon($tab[1]); ?><?php echo e($tab[0]); ?><?php if (isset($counts[$key])) { ?><span><?php echo $counts[$key]; ?></span><?php } ?></a>
    <?php } ?>
  </nav>

  <main>
    <?php if ($notice !== '') { ?>
    <div class="alert alert--success" role="status"><?php echo icon('check'); ?><p><?php echo e($notice); ?></p></div>
    <?php } ?>

    <?php if ($view === 'dashboard') { ?>
    <div class="adm-head"><h1>Overview</h1><span style="color:var(--muted)">Signed in since <?php echo e($_SESSION['since']); ?></span></div>
    <div class="adm-cards">
      <div class="adm-card"><b><?php echo count($contacts); ?></b><span>contact submissions</span></div>
      <div class="adm-card"><b><?php echo count($subscribers); ?></b><span>newsletter subscribers</span></div>
      <div class="adm-card"><b><?php echo count($applications); ?></b><span>job applications</span></div>
    </div>
    <div class="panel" style="margin-bottom:24px">
      <h2>Homepage announcement</h2>
      <?php if ($announcement !== '') { ?>
      <p style="padding:12px 14px;background:var(--accent-tint);border-radius:8px"><?php echo e($announcement); ?></p>
      <?php } else { ?>
      <p style="color:var(--muted)">No announcement is showing on the homepage.</p>
      <?php } ?>
      <a class="btn btn--ghost btn--sm" href="/admin/?view=announcement">Edit announcement</a>
    </div>
    <div class="panel">
      <h2>Latest inquiries</h2>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>Received</th><th>Name</th><th>Topic</th><th>Message</th></tr></thead>
          <tbody>
            <?php foreach (array_slice($contacts, 0, 5) as $row) { ?>
            <tr><td class="nowrap"><?php echo e(arr($row, 'received_at', '')); ?></td><td class="nowrap"><?php echo e(arr($row, 'name', '')); ?></td><td><?php echo e(arr($row, 'topic', '')); ?></td><td><?php echo e(excerpt(arr($row, 'message', ''), 90)); ?></td></tr>
            <?php } ?>
          </tbody>
        </table>
      </div>
    </div>

    <?php } elseif ($view === 'submissions') { ?>
    <div class="adm-head"><h1>Contact submissions</h1><a class="btn btn--ghost btn--sm" href="/data/contact_submissions.csv"><?php echo icon('download', 'icon--sm'); ?> Export CSV</a></div>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>Received</th><th>Name</th><th>Email</th><th>Phone</th><th>Topic</th><th>Message</th><th>IP address</th></tr></thead>
        <tbody>
          <?php foreach ($contacts as $row) { ?>
          <tr>
            <td class="nowrap"><?php echo e(arr($row, 'received_at', '')); ?></td>
            <td class="nowrap"><?php echo e(arr($row, 'name', '')); ?></td>
            <td><a href="mailto:<?php echo e(arr($row, 'email', '')); ?>"><?php echo e(arr($row, 'email', '')); ?></a></td>
            <td class="nowrap"><?php echo e(arr($row, 'phone', '')); ?></td>
            <td><?php echo e(arr($row, 'topic', '')); ?></td>
            <td class="msg"><?php echo e(arr($row, 'message', '')); ?></td>
            <td class="nowrap mono"><?php echo e(arr($row, 'ip_address', '')); ?></td>
          </tr>
          <?php } ?>
          <?php if (!$contacts) { ?><tr><td colspan="7">No submissions yet.</td></tr><?php } ?>
        </tbody>
      </table>
    </div>

    <?php } elseif ($view === 'newsletter') { ?>
    <div class="adm-head"><h1>Newsletter list</h1><a class="btn btn--ghost btn--sm" href="/data/newsletter.csv"><?php echo icon('download', 'icon--sm'); ?> Export CSV</a></div>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>Subscribed</th><th>Email</th><th>Source</th><th>IP address</th></tr></thead>
        <tbody>
          <?php foreach ($subscribers as $row) { ?>
          <tr>
            <td class="nowrap"><?php echo e(arr($row, 'subscribed_at', '')); ?></td>
            <td><?php echo e(arr($row, 'email', '')); ?></td>
            <td><?php echo e(arr($row, 'source', '')); ?></td>
            <td class="nowrap mono"><?php echo e(arr($row, 'ip_address', '')); ?></td>
          </tr>
          <?php } ?>
          <?php if (!$subscribers) { ?><tr><td colspan="4">No subscribers yet.</td></tr><?php } ?>
        </tbody>
      </table>
    </div>

    <?php } elseif ($view === 'applications') { ?>
    <div class="adm-head"><h1>Job applications</h1><a class="btn btn--ghost btn--sm" href="/data/applications.csv"><?php echo icon('download', 'icon--sm'); ?> Export CSV</a></div>
    <div class="table-wrap">
      <table class="table">
        <thead><tr><th>Received</th><th>Reference</th><th>Name</th><th>Email</th><th>Position</th><th>Resume</th></tr></thead>
        <tbody>
          <?php foreach ($applications as $row) { ?>
          <tr>
            <td class="nowrap"><?php echo e(arr($row, 'received_at', '')); ?></td>
            <td class="nowrap mono"><?php echo e(arr($row, 'reference', '')); ?></td>
            <td class="nowrap"><?php echo e(arr($row, 'name', '')); ?></td>
            <td><?php echo e(arr($row, 'email', '')); ?></td>
            <td><?php echo e(arr($row, 'position', '')); ?></td>
            <td><a href="<?php echo e(arr($row, 'resume', '')); ?>" target="_blank"><?php echo e(basename(arr($row, 'resume', ''))); ?></a></td>
          </tr>
          <?php } ?>
          <?php if (!$applications) { ?><tr><td colspan="6">No applications yet.</td></tr><?php } ?>
        </tbody>
      </table>
    </div>

    <?php } else { ?>
    <div class="adm-head"><h1>Homepage announcement</h1></div>
    <div class="panel">
      <p>This message appears in a banner at the top of the homepage. Leave it empty to hide the banner.</p>
      <form class="form" method="post" action="/admin/?view=announcement">
        <div class="field">
          <label for="announcement">Announcement text</label>
          <textarea id="announcement" name="announcement" rows="4"><?php echo e($announcement); ?></textarea>
          <span class="hint">Basic HTML is allowed, for example &lt;a href="/news"&gt;Read more&lt;/a&gt; or &lt;strong&gt;.</span>
        </div>
        <div class="form__actions">
          <button type="submit" class="btn btn--primary">Save announcement</button>
          <a href="/" target="_blank">Preview homepage</a>
        </div>
      </form>
    </div>
    <?php } ?>
  </main>
</div>
<?php } ?>

</body>
</html>
