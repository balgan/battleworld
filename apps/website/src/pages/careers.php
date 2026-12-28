<?php
$meta['title'] = 'Careers';
$meta['description'] = 'Current job openings and life at ' . $company['name'] . '.';

$jobs = jobs_all();
$values = (array) arr($company, 'values', array());

$benefits = array(
    array('heart', 'Health and wellness', 'Medical, dental and vision coverage from your first month, plus an employee assistance program for you and your family.'),
    array('dollar', 'Planning for the future', 'A retirement savings plan with a generous employer contribution and access to independent financial guidance.'),
    array('clock', 'Time to recharge', 'Paid vacation that grows with your service, paid holidays and two volunteer days every year.'),
    array('graduation', 'Room to grow', 'Tuition assistance, paid certifications and a mentor from day one.'),
    array('home', 'Flexibility', 'Flexible schedules wherever the role allows, and modern tools that make hybrid work straightforward.'),
    array('users', 'A team that cares', 'Colleagues who look out for each other, and leaders who know your name.'),
);

page_hero(
    'Careers at ' . $company['name'],
    'Do work that matters with people who care. We have ' . count($jobs) . ' open role' . (count($jobs) === 1 ? '' : 's') . ' right now.',
    array(array('Careers', null)),
    'Join our team'
);
?>

<section class="section" id="openings">
  <div class="container">
    <div class="section-head section-head--row">
      <div>
        <p class="eyebrow">Open positions</p>
        <h2>Current openings</h2>
      </div>
      <a class="link-arrow" href="/careers/apply">Send a general application <?php echo icon('arrow-right', 'icon--sm'); ?></a>
    </div>

    <?php if (!$jobs) { ?>
    <div class="empty"><?php echo icon('briefcase'); ?><p>We have no open positions at the moment. You are welcome to send a general application.</p></div>
    <?php } ?>

    <div class="job-list">
      <?php foreach ($jobs as $j) { ?>
      <article class="card job-row">
        <div>
          <h3><a href="<?php echo e($j['url']); ?>"><?php echo e($j['title']); ?></a></h3>
          <p><?php echo e(arr($j, 'summary', '')); ?></p>
          <ul class="job-meta">
            <li><?php echo icon('briefcase', 'icon--sm'); ?><?php echo e(arr($j, 'department', '')); ?></li>
            <li><?php echo icon('pin', 'icon--sm'); ?><?php echo e(arr($j, 'location', '')); ?></li>
            <li><?php echo icon('clock', 'icon--sm'); ?><?php echo e(arr($j, 'type', '')); ?></li>
            <li><?php echo icon('calendar', 'icon--sm'); ?>Posted <?php echo e(fmt_date($j['posted'], 'M j, Y')); ?></li>
          </ul>
        </div>
        <span class="job-row__go" aria-hidden="true"><?php echo icon('arrow-right'); ?></span>
      </article>
      <?php } ?>
    </div>
  </div>
</section>

<section class="section section--alt">
  <div class="container">
    <?php section_head('Why work here', 'Benefits that look after you', 'We want ' . $company['name'] . ' to be the best place you have ever worked.'); ?>
    <div class="grid grid--3">
      <?php foreach ($benefits as $b) { ?>
      <div class="card benefit">
        <span class="icon-badge"><?php echo icon($b[0]); ?></span>
        <h3><?php echo e($b[1]); ?></h3>
        <p><?php echo e($b[2]); ?></p>
      </div>
      <?php } ?>
    </div>
  </div>
</section>

<section class="section">
  <div class="container split">
    <div>
      <p class="eyebrow">How we hire</p>
      <h2>A straightforward process</h2>
      <p>We read every application. If your experience is a match, a member of our people team will be in touch within ten business days to arrange a first conversation.</p>
      <p><?php echo e($company['name']); ?> is an equal opportunity employer. We consider all qualified applicants without regard to race, color, religion, sex, sexual orientation, gender identity, national origin, disability or veteran status.</p>
      <p>Questions about an application? Email <a href="mailto:<?php echo e(arr($company, 'emails.careers', '')); ?>"><?php echo e(arr($company, 'emails.careers', '')); ?></a>.</p>
    </div>
    <ol class="steps">
      <li><div><h3>Apply online</h3><p>Choose a role, tell us about yourself and upload your resume.</p></div></li>
      <li><div><h3>Talk with our people team</h3><p>A short call to learn about you and answer your questions.</p></div></li>
      <li><div><h3>Meet the team</h3><p>An interview with the hiring manager and the colleagues you would work with.</p></div></li>
      <li><div><h3>Offer and welcome</h3><p>References, a written offer and a start date that works for you.</p></div></li>
    </ol>
  </div>
</section>
