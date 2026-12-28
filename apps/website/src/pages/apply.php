<?php
$meta['title'] = 'Apply | Careers';
$meta['description'] = 'Apply for a position at ' . $company['name'] . '.';

$apply_position = isset($_REQUEST['position']) ? (string) $_REQUEST['position'] : '';
$apply_values   = array();
$apply_errors   = array();
$submitted      = false;

// Arriving from a role page with ?role=<slug>
if (isset($_GET['role'])) {
    $role = find_by_slug(jobs_all(), (string) $_GET['role']);
    if ($role) {
        $apply_position = $role['title'];
    }
}

if (is_post()) {
    $apply_values = array(
        'name'  => trim(isset($_POST['name']) ? $_POST['name'] : ''),
        'email' => trim(isset($_POST['email']) ? $_POST['email'] : ''),
        'phone' => trim(isset($_POST['phone']) ? $_POST['phone'] : ''),
        'link'  => trim(isset($_POST['link']) ? $_POST['link'] : ''),
        'note'  => trim(isset($_POST['note']) ? $_POST['note'] : ''),
    );

    if ($apply_values['name'] === '') {
        $apply_errors[] = 'Please enter your full name.';
    }
    if (!filter_var($apply_values['email'], FILTER_VALIDATE_EMAIL)) {
        $apply_errors[] = 'Please enter a valid email address.';
    }

    $upload = isset($_FILES['resume']) ? $_FILES['resume'] : null;
    if (!$upload || $upload['error'] === UPLOAD_ERR_NO_FILE) {
        $apply_errors[] = 'Please attach your resume.';
    } elseif ($upload['error'] !== UPLOAD_ERR_OK) {
        $apply_errors[] = 'Your resume could not be uploaded. Files must be smaller than ' . round($config['uploads']['max_bytes'] / 1048576) . ' MB.';
    } else {
        $filename  = $upload['name'];
        $extension = pathinfo($filename, PATHINFO_EXTENSION);

        if (in_array($extension, $config['uploads']['blocked'])) {
            $apply_errors[] = 'That file type is not accepted. Please upload a PDF, Word or text document.';
        } elseif ($upload['size'] > $config['uploads']['max_bytes']) {
            $apply_errors[] = 'Your resume is larger than ' . round($config['uploads']['max_bytes'] / 1048576) . ' MB.';
        }
    }

    if (!$apply_errors) {
        $directory = UPLOAD_DIR . '/resumes';
        if (!is_dir($directory)) {
            mkdir($directory, 0775, true);
        }

        if (move_uploaded_file($upload['tmp_name'], $directory . '/' . $filename)) {
            $stored    = '/uploads/resumes/' . $filename;
            $reference = 'APP-' . date('ymd') . '-' . strtoupper(substr(md5(uniqid('', true)), 0, 5));

            csv_append('applications.csv', array(
                date('Y-m-d H:i:s'), $reference, $apply_values['name'], $apply_values['email'], $apply_values['phone'],
                $apply_position !== '' ? $apply_position : 'General application', $stored, $apply_values['note'], client_ip(),
            ));
            notify_admin('New job application ' . $reference, $apply_values['name'] . ' applied for ' . $apply_position . "\n" . abs_url($stored));
            $submitted = true;
        } else {
            $apply_errors[] = 'We could not save your resume. Please try again in a few minutes.';
        }
    }
}

page_hero(
    $submitted ? 'Application received' : 'Apply to join ' . $company['name'],
    $submitted ? '' : 'Tell us a little about yourself and attach your resume. It takes about five minutes.',
    array(array('Careers', '/careers'), array('Apply', null)),
    'Careers'
);
?>

<?php if ($submitted) { ?>
<section class="section">
  <div class="container">
    <div class="confirmation">
      <span class="confirmation__mark"><?php echo icon('check'); ?></span>
      <h2>Thank you, <?php echo e($apply_values['name']); ?>.</h2>
      <p class="lead">We have received your application<?php echo $apply_position !== '' ? ' for ' . e($apply_position) : ''; ?>. A confirmation has been sent to <?php echo e($apply_values['email']); ?>.</p>

      <div class="panel">
        <dl class="facts">
          <div><dt>Reference</dt><dd class="mono"><?php echo e($reference); ?></dd></div>
          <div><dt>Position</dt><dd><?php echo e($apply_position !== '' ? $apply_position : 'General application'); ?></dd></div>
          <div><dt>Received</dt><dd><?php echo e(date('F j, Y, g:i a')); ?></dd></div>
          <div><dt>Resume on file</dt><dd><a class="mono" href="<?php echo e($stored); ?>"><?php echo e($stored); ?></a></dd></div>
        </dl>
      </div>

      <p>Our people team reviews every application and will be in touch within ten business days. Please quote your reference if you contact <a href="mailto:<?php echo e(arr($company, 'emails.careers', '')); ?>"><?php echo e(arr($company, 'emails.careers', '')); ?></a>.</p>
      <p><a class="btn btn--primary" href="/careers">Back to careers</a></p>
    </div>
  </div>
</section>
<?php } else { ?>
<section class="section">
  <div class="container with-sidebar">
    <div>
      <?php include APP_ROOT . '/src/templates/apply_form.php'; ?>
    </div>
    <aside>
      <div class="panel panel--tint">
        <h2>Before you apply</h2>
        <ul style="padding-left:1.1em;margin:0;color:var(--ink-soft);font-size:.960rem">
          <li>Have your resume ready as a PDF or Word document.</li>
          <li>Choose the role you are applying for, or pick General application.</li>
          <li>We will confirm receipt on screen and by email.</li>
        </ul>
      </div>
      <div class="panel">
        <h2>Need an adjustment?</h2>
        <p>If you need a reasonable adjustment at any stage of the process, email <a href="mailto:<?php echo e(arr($company, 'emails.careers', '')); ?>"><?php echo e(arr($company, 'emails.careers', '')); ?></a>.</p>
      </div>
    </aside>
  </div>
</section>
<?php } ?>
