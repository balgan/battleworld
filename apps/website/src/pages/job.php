<?php
$slug = isset($_GET['slug']) ? (string) $_GET['slug'] : '';
$job = find_by_slug(jobs_all(), $slug);
if (!$job) {
    return not_found();
}

$meta['title'] = $job['title'] . ' | Careers';
$meta['description'] = arr($job, 'summary', '');

$regulatory = (array) arr($profile, 'regulatory', array());
$apply_position = $job['title'];
?>

<section class="page-hero">
  <div class="page-hero__bg" aria-hidden="true"><?php echo hero_pattern($theme['hero_pattern'], 'ph'); ?></div>
  <div class="container page-hero__inner">
    <?php breadcrumbs(array(array('Careers', '/careers'), array($job['title'], null))); ?>
    <p class="eyebrow"><?php echo e(arr($job, 'department', 'Careers')); ?></p>
    <h1><?php echo e($job['title']); ?></h1>
    <p class="page-hero__meta">
      <span><?php echo icon('pin', 'icon--sm'); ?><?php echo e(arr($job, 'location', '')); ?></span>
      <span><?php echo icon('clock', 'icon--sm'); ?><?php echo e(arr($job, 'type', '')); ?></span>
      <span><?php echo icon('calendar', 'icon--sm'); ?>Posted <?php echo e(fmt_date($job['posted'])); ?></span>
      <span><?php echo icon('tag', 'icon--sm'); ?>Ref. <?php echo e($job['ref']); ?></span>
    </p>
  </div>
</section>

<section class="section">
  <div class="container with-sidebar">
    <div>
      <div class="prose">
        <h2>About the role</h2>
        <p class="lead"><?php echo e(arr($job, 'summary', '')); ?></p>
        <p>This is a <?php echo e(strtolower(arr($job, 'type', 'full-time'))); ?> position in our <?php echo e(arr($job, 'department', '')); ?> team, based in <?php echo e(arr($job, 'location', '')); ?>. You will work alongside experienced colleagues and report to the department lead.</p>

        <h2>What you will bring</h2>
        <ul>
          <li>Relevant experience in <?php echo e(strtolower(arr($job, 'department', 'a similar role'))); ?> or a closely related field</li>
          <li>Clear written and spoken communication, and a genuine interest in helping <?php echo e(customer_word(true)); ?> and colleagues</li>
          <li>Care and discretion when handling confidential information<?php if ($regulatory) { ?>, including awareness of <?php echo e(human_list(array_slice($regulatory, 0, 2))); ?> requirements<?php } ?></li>
          <li>Comfort with everyday business software and a willingness to learn our systems</li>
          <li>Eligibility to work in the United States</li>
        </ul>

        <h2>What we offer</h2>
        <ul>
          <li>Competitive pay, reviewed every year</li>
          <li>Medical, dental and vision coverage from your first month</li>
          <li>Retirement savings plan with employer contribution</li>
          <li>Paid vacation, holidays and two volunteer days</li>
          <li>Tuition assistance and paid professional certifications</li>
        </ul>
      </div>

      <hr id="apply">

      <h2 style="font-size:1.550rem">Apply for this role</h2>
      <?php include APP_ROOT . '/src/templates/apply_form.php'; ?>
    </div>

    <aside>
      <div class="panel">
        <h2>Role summary</h2>
        <dl class="facts">
          <div><dt>Department</dt><dd><?php echo e(arr($job, 'department', '')); ?></dd></div>
          <div><dt>Location</dt><dd><?php echo e(arr($job, 'location', '')); ?></dd></div>
          <div><dt>Type</dt><dd><?php echo e(arr($job, 'type', '')); ?></dd></div>
          <div><dt>Posted</dt><dd><?php echo e(fmt_date($job['posted'], 'M j, Y')); ?></dd></div>
          <div><dt>Reference</dt><dd><?php echo e($job['ref']); ?></dd></div>
        </dl>
        <p style="margin-top:20px"><a class="btn btn--primary btn--block" href="#apply">Apply now</a></p>
      </div>
      <div class="panel panel--tint">
        <h2>Other openings</h2>
        <ul class="link-list">
          <?php foreach (jobs_all() as $j) { if ($j['slug'] === $job['slug']) { continue; } ?>
          <li><a href="<?php echo e($j['url']); ?>"><?php echo e($j['title']); ?> <?php echo icon('arrow-right', 'icon--sm'); ?></a></li>
          <?php } ?>
        </ul>
      </div>
    </aside>
  </div>
</section>
