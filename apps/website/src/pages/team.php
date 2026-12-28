<?php
$meta['title'] = 'Leadership';
$meta['description'] = 'Meet the leadership team and key contacts at ' . $company['name'] . '.';

$executives = people_executives();
$others     = people_public();

page_hero(
    'Leadership',
    'The people who lead ' . $company['name'] . ' and the colleagues you are most likely to hear from.',
    array(array('About', '/about'), array('Leadership', null)),
    'Our people'
);

$chief = $executives ? array_shift($executives) : null;
?>

<section class="section">
  <div class="container">
    <?php section_head('Executive team', 'Senior leadership', '', 'section-head--left'); ?>
    <div class="grid grid--3">
      <?php if ($chief) { ?>
      <article class="card person person--lead" id="<?php echo e(slugify($chief['name'])); ?>">
        <?php echo avatar($chief['name'], 'avatar--lg'); ?>
        <div class="person__body">
          <h3 class="person__name"><?php echo e($chief['name']); ?></h3>
          <p class="person__title"><?php echo e($chief['title']); ?></p>
          <p class="person__bio" style="margin-top:14px"><?php echo e(arr($chief, 'bio', '')); ?></p>
          <p class="person__contact" style="border:0;padding:0"><a href="mailto:<?php echo e($chief['email']); ?>"><?php echo icon('mail', 'icon--sm'); ?><?php echo e($chief['email']); ?></a></p>
        </div>
      </article>
      <?php } ?>

      <?php foreach ($executives as $p) { ?>
      <article class="card person" id="<?php echo e(slugify($p['name'])); ?>">
        <div class="person__head">
          <?php echo avatar($p['name'], 'avatar--md'); ?>
          <div>
            <h3 class="person__name"><?php echo e($p['name']); ?></h3>
            <p class="person__title"><?php echo e($p['title']); ?></p>
          </div>
        </div>
        <p class="person__bio"><?php echo e(arr($p, 'bio', '')); ?></p>
        <p class="person__contact"><a href="mailto:<?php echo e($p['email']); ?>"><?php echo icon('mail', 'icon--sm'); ?><?php echo e($p['email']); ?></a></p>
      </article>
      <?php } ?>
    </div>
  </div>
</section>

<?php if ($others) { ?>
<section class="section section--alt">
  <div class="container">
    <?php section_head('Key contacts', 'Managers and team leads', 'Department leads across our ' . count(offices_all()) . ' locations.', 'section-head--left'); ?>
    <div class="grid grid--3">
      <?php foreach ($others as $p) { ?>
      <article class="card person" id="<?php echo e(slugify($p['name'])); ?>">
        <div class="person__head">
          <?php echo avatar($p['name']); ?>
          <div>
            <h3 class="person__name" style="font-size:1.120rem"><?php echo e($p['name']); ?></h3>
            <p class="person__title"><?php echo e($p['title']); ?></p>
            <p class="person__dept"><?php echo e(arr($p, 'department', '')); ?><?php if (arr($p, 'office', '') !== '') { ?> &middot; <?php echo e($p['office']); ?><?php } ?></p>
          </div>
        </div>
        <p class="person__bio"><?php echo e(arr($p, 'bio', '')); ?></p>
        <p class="person__contact"><a href="mailto:<?php echo e($p['email']); ?>"><?php echo icon('mail', 'icon--sm'); ?><?php echo e($p['email']); ?></a></p>
      </article>
      <?php } ?>
    </div>
  </div>
</section>
<?php } ?>

<section class="section section--cta">
  <div class="container">
    <div class="cta">
      <div>
        <h2>Want to join the team?</h2>
        <p>We are always looking for talented people who share our values. See our current openings.</p>
      </div>
      <div class="cta__actions">
        <a class="btn btn--primary btn--lg" href="/careers">View open roles</a>
      </div>
    </div>
  </div>
</section>
