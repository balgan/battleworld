<?php
$meta['title'] = 'Locations';
$meta['description'] = 'Addresses, phone numbers and hours for every ' . $company['name'] . ' location.';

$offices = offices_all();
$hq = array_shift($offices);

page_hero(
    'Our locations',
    count($offices) + 1 . ' locations serving ' . arr($company, 'hq.city', 'our community') . ' and the surrounding area.',
    array(array('Locations', null)),
    'Find us'
);
?>

<section class="section">
  <div class="container">
    <div class="grid grid--3">
      <article class="card location location--hq" id="headquarters">
        <?php echo map_tile($hq['street'] . $hq['city']); ?>
        <div class="location__body">
          <span class="tag tag--accent" style="align-self:flex-start">Headquarters</span>
          <h2><?php echo e($company['name']); ?></h2>
          <address>
            <?php echo e($hq['street']); ?><br>
            <?php echo e(office_line($hq)); ?>
          </address>
          <ul class="location__rows">
            <li><?php echo icon('phone', 'icon--sm'); ?><a href="<?php echo e(tel_href($hq['phone'])); ?>"><?php echo e($hq['phone']); ?></a></li>
            <li><?php echo icon('mail', 'icon--sm'); ?><a href="mailto:<?php echo e(arr($company, 'emails.info', '')); ?>"><?php echo e(arr($company, 'emails.info', '')); ?></a></li>
            <li><?php echo icon('clock', 'icon--sm'); ?><span>Monday to Friday, 8:00 am to 5:30 pm</span></li>
          </ul>
        </div>
      </article>

      <?php foreach ($offices as $o) { ?>
      <article class="card location" id="<?php echo e(slugify($o['name'])); ?>">
        <?php echo map_tile($o['name'] . $o['street']); ?>
        <div class="location__body">
          <h3><?php echo e($o['name']); ?></h3>
          <address>
            <?php if ($o['street'] !== '') { echo e($o['street']) . '<br>'; } ?>
            <?php echo e(office_line($o)); ?>
          </address>
          <ul class="location__rows">
            <?php if ($o['phone'] !== '') { ?>
            <li><?php echo icon('phone', 'icon--sm'); ?><a href="<?php echo e(tel_href($o['phone'])); ?>"><?php echo e($o['phone']); ?></a></li>
            <?php } ?>
            <li><?php echo icon('clock', 'icon--sm'); ?><span>Monday to Friday, 8:30 am to 5:00 pm</span></li>
          </ul>
        </div>
      </article>
      <?php } ?>
    </div>
  </div>
</section>

<section class="section section--alt">
  <div class="container split">
    <div>
      <p class="eyebrow">Before you visit</p>
      <h2>Good to know</h2>
      <p>Free parking and step-free access are available at every location. If you need an interpreter or any other assistance, let us know ahead of your visit and we will arrange it.</p>
      <p>Holiday hours can differ from those shown. Please call ahead if you are planning to visit around a public holiday.</p>
    </div>
    <div class="panel">
      <h2>Mailing address</h2>
      <address style="margin-bottom:18px;color:var(--ink-soft)">
        <?php echo e(arr($company, 'legal_name', $company['name'])); ?><br>
        <?php echo e($hq['street']); ?><br>
        <?php echo e(office_line($hq)); ?>
      </address>
      <a class="btn btn--primary" href="/contact">Send us a message</a>
    </div>
  </div>
</section>
