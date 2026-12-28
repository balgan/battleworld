<?php
$meta['title'] = 'About us';
$meta['description'] = 'Learn about ' . $company['name'] . ': our story, mission, values and the people behind our work.';

$about    = (array) arr($company, 'about_long', array());
$values   = (array) arr($company, 'values', array());
$history  = (array) arr($company, 'history', array());
$certs    = (array) arr($company, 'certifications', array());
$partners = (array) arr($company, 'partners', array());
$stats    = (array) arr($company, 'stats', array());
$leaders  = array_slice(people_executives(), 0, 4);
$hq       = (array) arr($company, 'hq', array());

page_hero(
    'About ' . $company['name'],
    arr($company, 'description', ''),
    array(array('About', null)),
    'Our story'
);
?>

<section class="section">
  <div class="container with-sidebar">
    <div class="prose">
      <h2>Who we are</h2>
      <?php foreach ($about as $paragraph) { ?>
      <p><?php echo e($paragraph); ?></p>
      <?php } ?>
    </div>
    <aside>
      <div class="panel">
        <h2>At a glance</h2>
        <dl class="facts">
          <div><dt>Founded</dt><dd><?php echo e(arr($company, 'founded', '')); ?></dd></div>
          <div><dt>Headquarters</dt><dd><?php echo e(arr($hq, 'city', '')); ?>, <?php echo e(arr($hq, 'state', '')); ?></dd></div>
          <div><dt>Locations</dt><dd><?php echo count(offices_all()); ?></dd></div>
          <?php if (arr($company, 'employee_count')) { ?>
          <div><dt>Team members</dt><dd><?php echo e(number_format((int) $company['employee_count'])); ?></dd></div>
          <?php } ?>
          <div><dt>Sector</dt><dd><?php echo e(arr($site, 'meta.industry_name', arr($profile, 'name', ''))); ?></dd></div>
        </dl>
      </div>
    </aside>
  </div>
</section>

<section class="section section--tight">
  <div class="container">
    <div class="mission">
      <p class="eyebrow">Our mission</p>
      <p><?php echo e(arr($company, 'mission', '')); ?></p>
    </div>
  </div>
</section>

<?php if ($stats) { ?>
<section class="section section--tight" aria-label="Key figures">
  <div class="container">
    <dl class="stats">
      <?php foreach ($stats as $stat) { ?>
      <div class="stat"><dt><?php echo e(arr($stat, 'label', '')); ?></dt><dd><?php echo e(arr($stat, 'value', '')); ?></dd></div>
      <?php } ?>
    </dl>
  </div>
</section>
<?php } ?>

<?php if ($values) { ?>
<section class="section" id="values">
  <div class="container">
    <?php section_head('What guides us', 'Our values', 'The principles behind every decision we make.'); ?>
    <div class="grid grid--4">
      <?php foreach ($values as $i => $value) { ?>
      <div class="card">
        <span class="icon-badge"><?php echo icon(array('star', 'users', 'shield', 'leaf')[$i % 4]); ?></span>
        <h3><?php echo e(arr($value, 'title', '')); ?></h3>
        <p><?php echo e(arr($value, 'text', '')); ?></p>
      </div>
      <?php } ?>
    </div>
  </div>
</section>
<?php } ?>

<?php if ($history) { ?>
<section class="section section--alt" id="history">
  <div class="container split" style="align-items:start">
    <div>
      <p class="eyebrow">Our history</p>
      <h2>From <?php echo e(arr($company, 'founded', '')); ?> to today</h2>
      <p><?php echo e($company['name']); ?> has grown steadily since <?php echo e(arr($company, 'founded', 'our founding')); ?>, and we are still guided by the same commitment to the <?php echo e(customer_word(true)); ?> and communities we serve.</p>
      <a class="link-arrow" href="/news">Read our latest news <?php echo icon('arrow-right', 'icon--sm'); ?></a>
    </div>
    <ol class="timeline">
      <?php foreach ($history as $item) { ?>
      <li>
        <time><?php echo e(arr($item, 'year', '')); ?></time>
        <p><?php echo e(arr($item, 'text', '')); ?></p>
      </li>
      <?php } ?>
    </ol>
  </div>
</section>
<?php } ?>

<?php if ($leaders) { ?>
<section class="section" id="leadership">
  <div class="container">
    <div class="section-head section-head--row">
      <div>
        <p class="eyebrow">Leadership</p>
        <h2>The team behind <?php echo e($company['name']); ?></h2>
      </div>
      <a class="link-arrow" href="/team">Meet the full team <?php echo icon('arrow-right', 'icon--sm'); ?></a>
    </div>
    <div class="grid grid--4">
      <?php foreach ($leaders as $p) { ?>
      <a class="card person" href="/team#<?php echo e(slugify($p['name'])); ?>">
        <?php echo avatar($p['name'], 'avatar--md'); ?>
        <h3 class="person__name" style="margin-top:16px"><?php echo e($p['name']); ?></h3>
        <p class="person__title"><?php echo e($p['title']); ?></p>
      </a>
      <?php } ?>
    </div>
  </div>
</section>
<?php } ?>

<section class="section section--alt" id="accreditation">
  <div class="container">
    <?php if ($certs) { ?>
    <?php section_head('Standards', 'Certifications and accreditation', 'Independent recognition of how we work and how we protect information.'); ?>
    <ul class="cert-grid">
      <?php foreach ($certs as $cert) { ?>
      <li><?php echo icon('shield'); ?><span><?php echo e($cert); ?></span></li>
      <?php } ?>
    </ul>
    <?php } ?>

    <?php if ($partners) { ?>
    <div style="margin-top:clamp(40px,5vw,64px)">
      <?php section_head('Working together', 'Partners and affiliations'); ?>
      <ul class="partner-grid">
        <?php foreach ($partners as $partner) { ?><li><?php echo e($partner); ?></li><?php } ?>
      </ul>
    </div>
    <?php } ?>
  </div>
</section>

<section class="section" id="downloads">
  <div class="container split" style="align-items:start">
    <div>
      <p class="eyebrow">Resources</p>
      <h2>Company documents</h2>
      <p>Download an overview of <?php echo e($company['name']); ?>, our services guide or the press kit for journalists and partners. For anything else, contact <a href="mailto:<?php echo e(arr($company, 'emails.press', '')); ?>"><?php echo e(arr($company, 'emails.press', '')); ?></a>.</p>
    </div>
    <ul class="download-list">
      <li><a class="download" href="/download.php?file=company-overview.pdf">
        <span class="download__icon"><?php echo icon('document'); ?></span>
        <span><strong>Company overview</strong><small>PDF brochure: who we are, what we do, where to find us</small></span>
        <?php echo icon('download'); ?></a></li>
      <li><a class="download" href="/download.php?file=services-guide.pdf">
        <span class="download__icon"><?php echo icon('document'); ?></span>
        <span><strong>Services guide</strong><small>PDF: a closer look at each of our services</small></span>
        <?php echo icon('download'); ?></a></li>
      <li><a class="download" href="/download.php?file=press-kit.pdf">
        <span class="download__icon"><?php echo icon('megaphone'); ?></span>
        <span><strong>Press kit</strong><small>PDF fact sheet, leadership and media contacts</small></span>
        <?php echo icon('download'); ?></a></li>
      <li><a class="download" href="/logo.svg" download="<?php echo e(slugify($company['name'])); ?>-logo.svg">
        <span class="download__icon"><?php echo icon('tag'); ?></span>
        <span><strong>Logo</strong><small>SVG, for editorial use</small></span>
        <?php echo icon('download'); ?></a></li>
    </ul>
  </div>
</section>
